import React from 'react';
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMapEvents } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';

function MapSelection({ coordinates, onSelect }) {
  useMapEvents({
    click({ latlng }) {
      onSelect({ latitude: latlng.lat.toFixed(6), longitude: latlng.wrap().lng.toFixed(6) });
    },
  });
  if (!coordinates.latitude || !coordinates.longitude) return null;
  const point = [Number(coordinates.latitude), Number(coordinates.longitude)];
  if (!point.every(Number.isFinite) || Math.abs(point[0]) > 90 || Math.abs(point[1]) > 180) return null;
  return <CircleMarker center={point} radius={7} pathOptions={{ color: '#059669' }} />;
}

export default function AddressMap({ city, coordinates, onSelect, markers = [] }) {
  const bounds = markers.map(([, address]) => [address.latitude, address.longitude]);
  return <div className="space-y-2">
    {onSelect && <p className="text-sm text-slate-500">Select your location on the map or enter its coordinates manually.</p>}
    <MapContainer {...(bounds.length > 1 ? { bounds, boundsOptions: { padding: [24, 24], maxZoom: 14 } } :
      { center: [city.latitude, city.longitude], zoom: 12 })} scrollWheelZoom={false}
      className="isolate h-64 w-full rounded-xl">
      <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' />
      {onSelect && <MapSelection coordinates={coordinates} onSelect={onSelect} />}
      {markers.map(([label, address]) => <CircleMarker key={label} center={[address.latitude, address.longitude]} radius={7}>
        <Tooltip permanent>{label}</Tooltip>
      </CircleMarker>)}
    </MapContainer>
  </div>;
}
