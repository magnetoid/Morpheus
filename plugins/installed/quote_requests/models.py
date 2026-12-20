"""What a product sold by quote is, and what a visitor asked for (v0.228.0)."""

from __future__ import annotations

import uuid

from django.db import models


class QuoteProduct(models.Model):
    """A product the merchant sells by quote: no price, no cart, a quote form."""

    product = models.OneToOneField(
        'catalog.Product', on_delete=models.CASCADE, related_name='quote_only'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f'{self.product} (by quote)'


class QuoteRequest(models.Model):
    """A visitor's request for a quote. Its draft quote is b2b's."""

    USE_CHOICES = [
        ('home', 'At home'),
        ('clinic', 'A clinic, gym or spa'),
        ('resale', 'To resell'),
    ]
    STATE_CHOICES = [
        ('new', 'New'),
        ('quoted', 'Quoted'),
        ('closed', 'Closed'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True)
    use = models.CharField(max_length=10, choices=USE_CHOICES)
    country = models.CharField(max_length=2)
    quantity = models.PositiveSmallIntegerField(default=1)
    message = models.TextField(blank=True)
    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='quote_requests',
    )
    page_url = models.CharField(max_length=500, blank=True)
    state = models.CharField(max_length=10, choices=STATE_CHOICES, default='new', db_index=True)
    quote = models.OneToOneField(
        'b2b.Quote',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='quote_request',
    )
    lead_id = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.name} <{self.email}>'
