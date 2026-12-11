# 🛒 E-Commerce REST API

![tests](https://github.com/kumarvijay35/ecommerce-api/actions/workflows/tests.yml/badge.svg)

A deployed REST API for an online store, built with **Django REST Framework**: user accounts, product catalogue, cart, orders and live Razorpay payments.

## 🚀 Live

|                        |                                                                   |
| ---------------------- | ----------------------------------------------------------------- |
| **API docs (ReDoc)**   | https://ecommerce-api-production-695c8.up.railway.app/api/redoc/  |
| **API docs (Swagger)** | https://ecommerce-api-production-695c8.up.railway.app/api/docs/   |
| **OpenAPI schema**     | https://ecommerce-api-production-695c8.up.railway.app/api/schema/ |
| **Base URL**           | `https://ecommerce-api-production-695c8.up.railway.app`           |

## ⚙️ Tech Stack

- **Python 3.11**, **Django 5.2**, Django REST Framework
- **PostgreSQL** in production, configured with `dj-database-url` (SQLite locally)
- **JWT** auth with `djangorestframework-simplejwt`: 15-minute access tokens, refresh-token rotation and blacklist-based logout
- **Razorpay** payments with server-side HMAC-SHA256 signature verification
- **Celery** task for the order confirmation email (Redis broker when a worker is running)
- **drf-spectacular** for OpenAPI 3 docs
- **Gunicorn** + **WhiteNoise**, deployed on **Railway**
- **pytest** + **GitHub Actions** CI against PostgreSQL

## 📦 Features

**Catalogue and orders**

- Products and categories, with seller-only creation and owner-only editing
- Shopping cart and order placement with order history
- The price paid is stored on each order item, so later price changes don't alter past orders

**Auth and access control**

- JWT registration and login, 15-minute access tokens, refresh-token rotation and logout that blacklists the refresh token
- Custom user model with a seller role, enforced by a custom DRF permission class
- DRF rate limiting: 60/min anonymous, 200/min per user, and a stricter 5/min on login to slow password guessing

**Payments**

- Razorpay order creation when an order is placed
- Payment verification recomputes the HMAC-SHA256 signature on the server and compares it in constant time (`hmac.compare_digest`)
- Idempotent verification: the order row is locked with `select_for_update()`, and a repeated request returns "already verified" without a second email
- The confirmation email is queued with `transaction.on_commit`, so it is only sent after the payment is saved

**Data consistency and performance**

- Stock is reserved with an atomic `UPDATE ... WHERE stock >= qty` (`F()` expression) inside a transaction, so two buyers can never take the last item; an out-of-stock cart returns 409 and nothing changes
- N+1 queries removed with `select_related` / `prefetch_related`: product list **41 → 1 query** (20 products), order history **41 → 3 queries** (10 orders × 3 items), enforced by query-count tests
- Indexes on `razorpay_order_id` (payment lookup) and `(user, -created_at)` (order history)

## 🧪 Tests

21 pytest tests run on every push in GitHub Actions, against PostgreSQL:

- Users, products and orders API behaviour, including seller permissions
- Payments: valid and invalid signatures, idempotent repeat verification, another user's order (404), missing fields
- Orders: stock reduction and cart clearing, out-of-stock rollback
- Query-count tests that fail if N+1 queries come back

External services (Razorpay, email) are mocked.

```bash
pytest -v
```

## 🛠️ Local Setup

```bash
git clone https://github.com/kumarvijay35/ecommerce-api.git
cd ecommerce-api
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Without `DATABASE_URL`, the app uses a local SQLite database. Celery tasks run immediately in the web process unless `CELERY_TASK_ALWAYS_EAGER=False` and a worker is started:

```bash
celery -A core worker -l info
```

## 🔑 Environment Variables

| Variable                                  | Description                                       |
| ----------------------------------------- | ------------------------------------------------- |
| `DJANGO_SECRET_KEY`                       | Django secret key                                 |
| `DEBUG`                                   | `False` in production                             |
| `DATABASE_URL`                            | PostgreSQL connection string                      |
| `ALLOWED_HOSTS`                           | Comma-separated allowed hosts                     |
| `RAZORPAY_KEY_ID`                         | Razorpay public key                               |
| `RAZORPAY_KEY_SECRET`                     | Razorpay secret (never commit)                    |
| `CELERY_BROKER_URL`                       | Redis URL for Celery                              |
| `CELERY_TASK_ALWAYS_EAGER`                | `False` when a Celery worker is running           |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | SMTP credentials (console email backend if unset) |

## 📡 API Endpoints

Full interactive reference: **[/api/redoc/](https://ecommerce-api-production-695c8.up.railway.app/api/redoc/)**

| Method           | Endpoint                      | Description                        | Auth   |
| ---------------- | ----------------------------- | ---------------------------------- | ------ |
| POST             | `/api/users/register/`        | Register                           | No     |
| POST             | `/api/users/login/`           | Log in, get JWT pair (5/min limit) | No     |
| POST             | `/api/users/token/refresh/`   | New access + refresh token         | No     |
| POST             | `/api/users/logout/`          | Blacklist refresh token            | No     |
| GET/PUT          | `/api/users/profile/`         | View/edit profile                  | Yes    |
| GET              | `/api/products/`              | List products                      | No     |
| POST             | `/api/products/`              | Create product                     | Seller |
| GET              | `/api/products/<id>/`         | Product detail                     | No     |
| PUT/PATCH/DELETE | `/api/products/<id>/`         | Edit/delete product                | Owner  |
| GET              | `/api/products/my-products/`  | Seller's own products              | Seller |
| GET              | `/api/products/categories/`   | List categories                    | No     |
| GET/POST/DELETE  | `/api/orders/cart/`           | Cart operations                    | Yes    |
| POST             | `/api/orders/place-order/`    | Place order, create Razorpay order | Yes    |
| POST             | `/api/orders/verify-payment/` | Verify Razorpay payment            | Yes    |
| GET              | `/api/orders/my-orders/`      | Order history                      | Yes    |
| GET              | `/api/orders/<id>/`           | Order detail                       | Yes    |

## 📄 License

MIT
