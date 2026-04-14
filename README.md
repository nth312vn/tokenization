# Tokenization/Detokenization System

Enterprise-grade tokenization system with multi-database architecture and HashiCorp Vault Transit integration for envelope encryption.

## Features

- **Multi-Database Architecture**: Separation of Admin DB and Tokenization DB Cluster
- **Envelope Encryption**: Integration with HashiCorp Vault Transit for DEK management
- **Role-Based Access Control**: Fine-grained permissions for systems and domains
- **Auto-Provisioning**: Automatic schema and table creation with idempotent operations
- **Audit Logging**: Comprehensive audit trail for all operations
- **Master/Replica Support**: Optimized read/write operations
- **Batch Operations**: Support for bulk tokenization/detokenization

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        API Layer                                │
├─────────────────────────────────────────────────────────────────┤
│  Tokenize API  │  Detokenize API  │  Admin API                  │
├─────────────────────────────────────────────────────────────────┤
│                      Service Layer                              │
│  Permission  │  Audit  │  Tokenization  │  Provisioning  │  KMS │
├─────────────────────────────────────────────────────────────────┤
│                     Database Layer                              │
│  Admin DB (PostgreSQL)  │  Tokenization DB (PostgreSQL)         │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    HashiCorp Vault Transit
```

## Quick Start

### Prerequisites

- Python 3.11+
- PostgreSQL 14+
- HashiCorp Vault 1.9+ (with Transit secrets engine)
- Redis 6+ (optional, for caching)

### Installation

```bash
# Clone repository
git clone <repository-url>
cd tokenization

# Install dependencies
poetry install

# Or with pip
pip install -e .
```

### Configuration

Create a `.env` file:

```env
# Application
TOKEN_APP_NAME="Tokenization System"
TOKEN_ENVIRONMENT="development"
TOKEN_DEBUG=true

# API
TOKEN_API_HOST="0.0.0.0"
TOKEN_API_PORT=8080

# Security
TOKEN_SECRET_KEY="your-secret-key-here"

# Admin Database
TOKEN_ADMIN_DB_HOST="localhost"
TOKEN_ADMIN_DB_PORT=5432
TOKEN_ADMIN_DB_DATABASE="tokenization_admin"
TOKEN_ADMIN_DB_USERNAME="postgres"
TOKEN_ADMIN_DB_PASSWORD="postgres"

# Tokenization Database
TOKEN_TOKEN_DB_HOST="localhost"
TOKEN_TOKEN_DB_PORT=5432
TOKEN_TOKEN_DB_DATABASE="tokenization_data"
TOKEN_TOKEN_DB_USERNAME="postgres"
TOKEN_TOKEN_DB_PASSWORD="postgres"

# Vault
TOKEN_VAULT_ENABLED=true
TOKEN_VAULT_URL="http://localhost:8200"
TOKEN_VAULT_TRANSIT_PATH="transit"
TOKEN_VAULT_KEY_NAME="tokenization-dek"
TOKEN_VAULT_TOKEN="your-vault-token"

# Cache (Redis)
TOKEN_CACHE_ENABLED=true
TOKEN_CACHE_HOST="localhost"
TOKEN_CACHE_PORT=6379
```

### Database Setup

```bash
# Run migrations
alembic upgrade head

# This creates:
# - Admin DB schema with all tables
# - Default admin user (username: admin, password: admin123)
# - Default permissions
```

### Vault Setup

```bash
# Enable Transit secrets engine
vault secrets enable transit

# Create encryption key
vault write -f transit/keys/tokenization-dek

# Set token
export VAULT_TOKEN="your-token"
```

### Running the Application

```bash
# Development
python -m tokenization.app

# Production with uvicorn
uvicorn tokenization.app:app --host 0.0.0.0 --port 8080 --workers 4
```

## API Usage

### Tokenize Data

```bash
curl -X POST http://localhost:8080/v1/tokenize \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer your-jwt-token" \
  -d '{
    "system": "payment_system",
    "domain": "card",
    "version": "v1",
    "data": [
      {
        "field": "card_number",
        "value": "4111111111111111"
      }
    ]
  }'
```

### Detokenize Data

```bash
curl -X POST http://localhost:8080/v1/detokenize \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer your-jwt-token" \
  -d '{
    "system": "payment_system",
    "domain": "card",
    "version": "v1",
    "tokens": [
      {
        "field": "card_number",
        "token": "tok_abc123..."
      }
    ]
  }'
```

### Create System

```bash
curl -X POST http://localhost:8080/v1/admin/systems \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer your-jwt-token" \
  -d '{
    "name": "Payment System",
    "slug": "payment_system",
    "description": "Payment card tokenization"
  }'
```

## Directory Structure

```
tokenization/
├── src/tokenization/
│   ├── api/              # API endpoints
│   ├── core/             # Configuration, Vault integration
│   ├── db/               # Database connections
│   ├── models/           # Database models, schemas
│   ├── services/         # Business logic
│   └── app.py            # FastAPI application
├── alembic/              # Database migrations
├── docs/                 # Documentation
├── tests/                # Tests
└── pyproject.toml        # Project configuration
```

## Security Considerations

1. **Envelope Encryption**: DEKs are generated by Vault, never by the application
2. **No Plaintext Keys**: Only encrypted DEKs are stored
3. **Audit Logging**: All operations logged with user context
4. **Permission Checks**: All operations require explicit permission
5. **Least Privilege**: Database users have minimal required permissions

## Performance

- **Caching**: Redis caching for permission checks
- **Connection Pooling**: Optimized pool sizes for different database types
- **Async Operations**: Fully async I/O for scalability
- **Batch Processing**: Support for bulk operations

## Monitoring

- Health check: `GET /health`
- Metrics endpoint: `GET /metrics` (Prometheus format)
- Audit logs: `GET /v1/admin/audit-logs`

## License

Copyright (c) 2024. All rights reserved.
