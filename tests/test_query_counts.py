"""
Query-count tests: guard against N+1 queries on the main list endpoints.
Data: 20 products (5 sellers, 4 categories) and 10 orders with 3 items each.
"""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from users.models import User
from products.models import Product, Category
from orders.models import Order, OrderItem


@pytest.fixture
def catalog(db):
    sellers = [
        User.objects.create_user(username=f"seller{i}", email=f"s{i}@x.com",
                                 password="pass1234", is_seller=True)
        for i in range(5)
    ]
    categories = [Category.objects.create(name=f"Cat {i}") for i in range(4)]
    return [
        Product.objects.create(seller=sellers[i % 5], category=categories[i % 4],
                               name=f"Product {i}", description="d",
                               price=100 + i, stock=50)
        for i in range(20)
    ]


@pytest.fixture
def buyer_with_orders(catalog):
    buyer = User.objects.create_user(username="buyer", email="b@x.com", password="pass1234")
    for o in range(10):
        order = Order.objects.create(user=buyer, total_price=300, shipping_address="Addr")
        for p in catalog[o:o + 3]:
            OrderItem.objects.create(order=order, product=p, quantity=1, price=p.price)
    return buyer


def count_queries(client, url):
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(url)
    assert response.status_code == 200
    return len(ctx.captured_queries)


@pytest.mark.django_db
def test_product_list_query_count(catalog):
    n = count_queries(APIClient(), "/api/products/")
    print(f"\nGET /api/products/ (20 products): {n} queries")
    assert n <= 3


@pytest.mark.django_db
def test_my_orders_query_count(buyer_with_orders):
    client = APIClient()
    client.force_authenticate(user=buyer_with_orders)
    n = count_queries(client, "/api/orders/my-orders/")
    print(f"\nGET /api/orders/my-orders/ (10 orders x 3 items): {n} queries")
    assert n <= 5