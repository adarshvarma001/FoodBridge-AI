import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve, sep } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';

// A fresh local Chrome instance provides Canvas and WebCodecs H.264 encoding.
async function inChrome(expression) {
  const chrome = process.env.CHROME_PATH ||
    'C:/Program Files/Google/Chrome/Application/chrome.exe';
  const temporaryRoot = resolve(tmpdir());
  const profile = await mkdtemp(join(temporaryRoot, 'foodbridge-hero-'));
  const browser = spawn(chrome, [
    '--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + profile,
    '--disable-background-networking', '--disable-sync', '--no-first-run', 'about:blank',
  ], { stdio: 'ignore', windowsHide: true });
  let launchError;
  browser.on('error', error => { launchError = error; });
  let socket;
  let closeBrowser;
  try {
    let port;
    for (let attempt = 0; !port && attempt < 100; attempt++) {
      if (launchError) throw launchError;
      const marker = await readFile(join(profile, 'DevToolsActivePort'), 'utf8').catch(() => '');
      port = Number(marker.split('\n')[0]);
      if (!port) await sleep(100);
    }
    if (!port) throw new Error('Chrome did not expose its local debugging port.');
    const tabs = await (await fetch('http://127.0.0.1:' + port + '/json/list')).json();
    socket = new WebSocket(tabs.find(tab => tab.type === 'page').webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      socket.addEventListener('open', resolve, { once: true });
      socket.addEventListener('error', reject, { once: true });
    });
    let requestId = 0;
    function send(method, params) {
      return new Promise((resolve, reject) => {
        const id = ++requestId;
        function handle(event) {
          const packet = JSON.parse(event.data);
          if (packet.id !== id) return;
          socket.removeEventListener('message', handle);
          if (packet.error) reject(new Error(packet.error.message));
          else resolve(packet.result);
        }
        socket.addEventListener('message', handle);
        socket.send(JSON.stringify({ id, method, params }));
      });
    }
    closeBrowser = () => send('Browser.close');
    const page = join(profile, 'renderer.html');
    await writeFile(page, '<!doctype html><title>FoodBridge local renderer</title>');
    await send('Page.enable');
    const ready = new Promise(resolve => {
      function handle(event) {
        if (JSON.parse(event.data).method !== 'Page.loadEventFired') return;
        socket.removeEventListener('message', handle);
        resolve();
      }
      socket.addEventListener('message', handle);
    });
    await send('Page.navigate', { url: pathToFileURL(page).href });
    await ready;
    const response = await send('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true,
    });
    if (response.exceptionDetails) {
      throw new Error(response.exceptionDetails.exception?.description || response.exceptionDetails.text);
    }
    return response.result.value;
  } finally {
    if (socket?.readyState === WebSocket.OPEN) {
      await Promise.race([closeBrowser(), sleep(1000)]).catch(() => {});
      socket.close();
    }
    if (browser.exitCode === null) browser.kill();
    if (resolve(profile).startsWith(temporaryRoot + sep) && dirname(profile) === temporaryRoot) {
      await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 250 });
    }
  }
}

async function renderHero() {
  const width = 1280;
  const height = 720;
  const fps = 24;
  const seconds = 14;
  const config = {
    codec: 'avc1.42001f', width, height, framerate: fps, bitrate: 900_000,
    avc: { format: 'avc' }, latencyMode: 'realtime',
  };
  if (!(await VideoEncoder.isConfigSupported(config)).supported) {
    throw new Error('Chrome cannot encode H.264.');
  }
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d', { alpha: false });
  const turn = 2 * Math.PI;
  const teal = '49,201,183';
  const green = '101,224,157';
  const color = (rgb, alpha) => 'rgba(' + rgb + ',' + alpha + ')';
  let seed = 10841;
  function random() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const particles = Array.from({ length: 88 }, () => ({
    x: random() * width, y: random() * height, phase: random() * turn,
    size: 0.6 + random() * 1.6, brightness: 0.09 + random() * 0.22,
    rgb: random() < 0.5 ? teal : green,
  }));
  // Three clusters sit around a lower hub, leaving the headline area quiet.
  const hubs = [
    [86, 304], [172, 378], [142, 533], [310, 456], [359, 574],
    [482, 555], [618, 612], [756, 488], [827, 568], [921, 613],
    [1023, 501], [1099, 401], [1181, 527], [1154, 325],
    [825, 196], [992, 262], [438, 209], [286, 155],
  ];
  const edges = [
    [0, 1], [1, 2], [1, 3], [2, 4], [3, 4], [3, 5], [4, 6], [5, 6],
    [5, 7], [6, 8], [7, 8], [7, 10], [8, 9], [9, 10], [9, 12], [10, 11],
    [10, 12], [11, 13], [12, 13], [11, 15], [14, 15], [3, 16], [16, 17],
  ];

  function glow(x, y, radius, rgb, strength) {
    const tint = ctx.createRadialGradient(x, y, 0, x, y, radius);
    tint.addColorStop(0, color(rgb, strength));
    tint.addColorStop(1, color(rgb, 0));
    ctx.fillStyle = tint;
    ctx.fillRect(x - radius, y - radius, 2 * radius, 2 * radius);
  }

  function dot(x, y, size, rgb, alpha) {
    ctx.beginPath();
    ctx.arc(x, y, size, 0, turn);
    ctx.fillStyle = color(rgb, alpha);
    ctx.fill();
  }

  function draw(frame) {
    const time = frame / (fps * seconds);
    const phase = time * turn;
    ctx.fillStyle = '#07111d';
    ctx.fillRect(0, 0, width, height);
    glow(165 + 28 * Math.sin(phase), 480, 490, '13,128,105', 0.43);
    glow(1095 + 24 * Math.cos(phase), 428, 480, '7,117,124', 0.32);
    glow(640, 694 + 16 * Math.cos(phase), 420, '10,97,78', 0.35);

    for (const p of particles) {
      const x = p.x + 15 * Math.sin(phase + p.phase);
      const y = p.y + 10 * Math.cos(phase + p.phase);
      const intensity = p.brightness * (0.78 + 0.2 * Math.cos(phase + p.phase));
      dot(x, y, p.size, p.rgb, intensity);
    }

    const nodes = hubs.map(([x, y], index) => [
      x + 10 * Math.sin(phase + index * 1.37),
      y + 9 * Math.cos(phase + index * 0.91),
    ]);
    edges.forEach(([from, to], index) => {
      const [x0, y0] = nodes[from];
      const [x1, y1] = nodes[to];
      const cx = (x0 + x1) / 2;
      const cy = (y0 + y1) / 2 - 14 - (index % 3) * 9;
      const rgb = index % 3 ? teal : green;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.quadraticCurveTo(cx, cy, x1, y1);
      ctx.strokeStyle = color(rgb, 0.19 + 0.04 * Math.cos(phase + index));
      ctx.lineWidth = 1;
      ctx.stroke();
      const progress = (time + index * 0.137) % 1;
      for (let i = 0; i < 5; i++) {
        const t = (progress + 1 - i * 0.027) % 1;
        const q = 1 - t;
        const x = q * q * x0 + 2 * q * t * cx + t * t * x1;
        const y = q * q * y0 + 2 * q * t * cy + t * t * y1;
        const alpha = 0.73 * Math.sin(Math.PI * t) ** 2 * (1 - i / 5);
        dot(x, y, 2.4 - i * 0.29, rgb, alpha);
      }
    });
    nodes.forEach(([x, y], index) => {
      const rgb = index < 7 ? green : teal;
      const intensity = 0.57 + 0.13 * Math.sin(phase + index);
      glow(x, y, 21, rgb, intensity * 0.4);
      dot(x, y, 2.8 + (index % 4) * 0.45, rgb, intensity);
    });
  }

  const samples = [];
  let decoderConfig;
  let failure;
  const encoder = new VideoEncoder({
    output(chunk, metadata) {
      const description = metadata.decoderConfig?.description;
      if (description && !decoderConfig) decoderConfig = new Uint8Array(description);
      const data = new Uint8Array(chunk.byteLength);
      chunk.copyTo(data);
      samples.push({ data, key: chunk.type === 'key', timestamp: chunk.timestamp });
    },
    error(error) { failure = error; },
  });
  encoder.configure(config);
  const frameTime = frame => Math.round(frame * 1_000_000 / fps);
  for (let i = 0; i < fps * seconds; i++) {
    while (encoder.encodeQueueSize > 8 && !failure) await new Promise(resolve => setTimeout(resolve, 2));
    if (failure) throw failure;
    draw(i);
    const timestamp = frameTime(i);
    const frame = new VideoFrame(canvas, { timestamp, duration: frameTime(i + 1) - timestamp });
    encoder.encode(frame, { keyFrame: i % (fps * 2) === 0 });
    frame.close();
  }
  await encoder.flush();
  encoder.close();
  if (failure) throw failure;
  if (!decoderConfig || samples.length !== fps * seconds ||
      samples.some((sample, i) => sample.timestamp !== frameTime(i))) {
    throw new Error('Chrome did not return an ordered H.264 sample for every frame.');
  }
  const asBase64 = bytes => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(new Blob(bytes));
  });
  return {
    width, height, fps, decoderConfig: await asBase64([decoderConfig]),
    video: await asBase64(samples.map(sample => sample.data)),
    sizes: samples.map(sample => sample.data.length),
    keys: samples.flatMap((sample, index) => sample.key ? [index + 1] : []),
  };
}

// Write a single, constant-rate AVC track with its sample table before the media.
function makeMp4({ width, height, fps, decoderConfig, video, sizes, keys }) {
  const bytes = (...parts) => Buffer.concat(parts);
  const ascii = value => Buffer.from(value, 'ascii');
  const u16 = value => { const buffer = Buffer.alloc(2); buffer.writeUInt16BE(value); return buffer; };
  const u32 = (...values) => {
    const buffer = Buffer.alloc(values.length * 4);
    values.forEach((value, index) => buffer.writeUInt32BE(value, index * 4));
    return buffer;
  };
  const box = (name, ...parts) => {
    const data = bytes(...parts);
    return bytes(u32(data.length + 8), ascii(name), data);
  };
  const full = (name, flags, ...parts) => box(name, u32(flags), ...parts);
  const duration = sizes.length;
  const matrix = u32(65536, 0, 0, 0, 65536, 0, 0, 0, 1073741824);
  const header = full('mvhd', 0, u32(0, 0, fps, duration, 65536), u16(256), Buffer.alloc(10),
    matrix, Buffer.alloc(24), u32(2));
  const track = full('tkhd', 7, u32(0, 0, 1, 0, duration), Buffer.alloc(16),
    matrix, u32(width * 65536, height * 65536));
  const mediaHeader = full('mdhd', 0, u32(0, 0, fps, duration), u16(0x55c4), u16(0));
  const handler = full('hdlr', 0, u32(0), ascii('vide'), Buffer.alloc(12), ascii('Video\0'));
  const information = full('vmhd', 1, Buffer.alloc(8));
  const references = box('dinf', full('dref', 0, u32(1), full('url ', 1)));
  const sample = box('avc1', Buffer.alloc(6), u16(1), Buffer.alloc(16), u16(width), u16(height),
    u32(0x00480000, 0x00480000, 0), u16(1), Buffer.alloc(32), u16(24), u16(65535),
    box('avcC', Buffer.from(decoderConfig, 'base64')));
  function movie(offset) {
    const table = box('stbl', full('stsd', 0, u32(1), sample),
      full('stts', 0, u32(1, duration, 1)), full('stsc', 0, u32(1, 1, duration, 1)),
      full('stsz', 0, u32(0, duration, ...sizes)), full('stco', 0, u32(1, offset)),
      full('stss', 0, u32(keys.length, ...keys)));
    return box('moov', header, box('trak', track,
      box('mdia', mediaHeader, handler, box('minf', information, references, table))));
  }
  const type = box('ftyp', ascii('isom'), u32(512), ascii('isomiso2avc1mp41'));
  const offset = type.length + movie(0).length + 8;
  return bytes(type, movie(offset), box('mdat', Buffer.from(video, 'base64')));
}

const output = process.argv[2] || fileURLToPath(new URL('../public/hero-video.mp4', import.meta.url));
const encoded = makeMp4(await inChrome('(' + renderHero.toString() + ')()'));
const temporaryFile = output + '.tmp';
await writeFile(temporaryFile, encoded, { flag: 'wx' });
try {
  await rename(temporaryFile, output);
} finally {
  await rm(temporaryFile, { force: true });
}
console.log('Wrote ' + encoded.length + ' bytes to ' + output);
