"""
Tests for placing orders and verifying Razorpay payments.
External services are mocked: no real Razorpay calls, no real emails.
"""
import hashlib
import hmac
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from orders.models import Cart, CartItem, Order
from products.models import Category, Product
from users.models import User

TEST_SECRET = "test_secret_key"


def sign(order_id, payment_id, secret=TEST_SECRET):
    """Compute the signature Razorpay would send for this payment."""
    message = f"{order_id}|{payment_id}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


@pytest.fixture(autouse=True)
def razorpay_secret(settings):
    settings.RAZORPAY_KEY_SECRET = TEST_SECRET


@pytest.fixture
def buyer(db):
    return User.objects.create_user(username="buyer", email="buyer@x.com", password="pass1234")


@pytest.fixture
def product(db):
    seller = User.objects.create_user(username="seller", email="seller@x.com",
                                      password="pass1234", is_seller=True)
    category = Category.objects.create(name="Electronics")
    return Product.objects.create(seller=seller, category=category, name="Headphones",
                                  description="d", price=2000, stock=5)


@pytest.fixture
def client(buyer):
    c = APIClient()
    c.force_authenticate(user=buyer)
    return c


@pytest.fixture
def unpaid_order(buyer):
    return Order.objects.create(user=buyer, total_price=2000, shipping_address="Addr",
                                razorpay_order_id="order_test123")


def add_to_cart(user, product, quantity):
    cart, _ = Cart.objects.get_or_create(user=user)
    CartItem.objects.create(cart=cart, product=product, quantity=quantity)


# ---------- placing orders ----------

@patch("orders.views.razorpay_client")
def test_place_order_reduces_stock_and_clears_cart(mock_razorpay, client, buyer, product):
    mock_razorpay.order.create.return_value = {"id": "order_abc"}
    add_to_cart(buyer, product, 2)

    response = client.post("/api/orders/place-order/", {"shipping_address": "Bangalore"})

    assert response.status_code == 201
    assert response.data["razorpay_order_id"] == "order_abc"
    product.refresh_from_db()
    assert product.stock == 3
    assert not CartItem.objects.filter(cart__user=buyer).exists()


@patch("orders.views.razorpay_client")
def test_place_order_rejects_when_out_of_stock(mock_razorpay, client, buyer, product):
    add_to_cart(buyer, product, 10)  # only 5 in stock

    response = client.post("/api/orders/place-order/", {"shipping_address": "Bangalore"})

    assert response.status_code == 409
    product.refresh_from_db()
    assert product.stock == 5                      # stock untouched
    assert Order.objects.count() == 0              # no order created
    assert CartItem.objects.filter(cart__user=buyer).exists()  # cart kept
    mock_razorpay.order.create.assert_not_called()


# ---------- verifying payments ----------

@patch("orders.views.send_order_confirmation_email")
def test_valid_signature_marks_order_paid_and_queues_email(
    mock_email, client, unpaid_order, django_capture_on_commit_callbacks
):
    payload = {
        "razorpay_order_id": "order_test123",
        "razorpay_payment_id": "pay_001",
        "razorpay_signature": sign("order_test123", "pay_001"),
    }
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/api/orders/verify-payment/", payload)

    assert response.status_code == 200
    unpaid_order.refresh_from_db()
    assert unpaid_order.payment_status == "paid"
    assert unpaid_order.status == "processing"
    mock_email.delay.assert_called_once()


@patch("orders.views.send_order_confirmation_email")
def test_invalid_signature_is_rejected(mock_email, client, unpaid_order):
    payload = {
        "razorpay_order_id": "order_test123",
        "razorpay_payment_id": "pay_001",
        "razorpay_signature": sign("order_test123", "pay_001", secret="wrong_secret"),
    }
    response = client.post("/api/orders/verify-payment/", payload)

    assert response.status_code == 400
    unpaid_order.refresh_from_db()
    assert unpaid_order.payment_status == "failed"
    mock_email.delay.assert_not_called()


@patch("orders.views.send_order_confirmation_email")
def test_repeated_verification_is_idempotent(
    mock_email, client, unpaid_order, django_capture_on_commit_callbacks
):
    payload = {
        "razorpay_order_id": "order_test123",
        "razorpay_payment_id": "pay_001",
        "razorpay_signature": sign("order_test123", "pay_001"),
    }
    with django_capture_on_commit_callbacks(execute=True):
        first = client.post("/api/orders/verify-payment/", payload)
        second = client.post("/api/orders/verify-payment/", payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.data["message"] == "Payment already verified"
    mock_email.delay.assert_called_once()  # no duplicate email


def test_cannot_verify_another_users_order(product, unpaid_order):
    other = User.objects.create_user(username="other", email="other@x.com", password="pass1234")
    c = APIClient()
    c.force_authenticate(user=other)
    payload = {
        "razorpay_order_id": "order_test123",
        "razorpay_payment_id": "pay_001",
        "razorpay_signature": sign("order_test123", "pay_001"),
    }
    response = c.post("/api/orders/verify-payment/", payload)

    assert response.status_code == 404
    unpaid_order.refresh_from_db()
    assert unpaid_order.payment_status == "unpaid"


def test_missing_fields_return_400(client):
    response = client.post("/api/orders/verify-payment/", {"razorpay_order_id": "order_test123"})
    assert response.status_code == 400