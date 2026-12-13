# Configuration

`load_config` reads Backend/.env with override=False; existing process environment values take precedence. Explicit factory environment takes precedence over APP_ENV. Factory overrides apply before validation but cannot change APP_ENV.

| Variable | Template/default | Purpose |
|---|---|---|
| APP_ENV | development | Environment selection |
| APP_NAME | FoodBridge AI | Public name |
| APP_VERSION | 1.0.0 | Application version |
| API_VERSION | v1 | API prefix |
| APP_HOST | 127.0.0.1 | Local binding |
| APP_PORT | 5000 | Port (1–65535) |
| APP_DEBUG | false | Development debug |
| SECRET_KEY | empty template | Flask secret |
| JWT_SECRET_KEY | empty template | JWT signing secret |
| JWT_ACCESS_TOKEN_MINUTES | 30 | Access lifetime |
| JWT_REFRESH_TOKEN_DAYS | 7 | Refresh lifetime |
| DATABASE_URL | empty | SQLAlchemy URI |
| TEST_DATABASE_URL | empty | Optional testing URI |
| CORS_ORIGINS | http://localhost:3000,http://127.0.0.1:3000 | Comma-separated origins |
| LOG_LEVEL | DEBUG in development | Logging threshold |
| MAX_CONTENT_LENGTH_MB | 10 | Request limit in MiB |
| RATELIMIT_STORAGE_URI | memory:// | Rate-limit storage |

Testing uses independent fixed test-only keys, WARNING logging, in-memory rate storage and SQLite in memory unless TEST_DATABASE_URL is supplied. Formal fixtures explicitly select SQLite. Production disables debug/testing, sets INFO logging and requires a postgresql+psycopg:// URI, nonempty origins without a literal wildcard and storage other than memory://. Non-testing secrets must be distinct strings of at least 32 characters. JWTs are accepted in headers.

Boolean parser accepts true/1/yes/on and false/0/no/off; integer parser checks bounds; list parser trims and removes empty entries. Never publish real secrets. Production checks are preliminary: URI prefix and storage checks do not prove connectivity or security; dotenv can load development settings and mutate process environment. Use explicit production configuration and managed secrets before deployment.
