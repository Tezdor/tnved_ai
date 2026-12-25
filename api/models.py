from django.db import models
from django.contrib.auth.models import User

class ProductRequest(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="product_requests"
    )
    description = models.TextField(blank=True, null=True)
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    image_url = models.URLField(blank=True, null=True)
    marketplace_tnved = models.JSONField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    analysis_in_progress = models.BooleanField(default=False)
    analysis_retry_data = models.JSONField(null=True, blank=True, editable=False)
    analysis_started_at = models.DateTimeField(
        null=True,
        blank=True
    )

    analysis_run_id = models.UUIDField(
        null=True,
        blank=True
    )

    def __str__(self):
        return f"Request #{self.id}"


class ModelResult(models.Model):
    request = models.ForeignKey(
        ProductRequest,
        on_delete=models.CASCADE,
        related_name='results'
    )

    model_name = models.CharField(max_length=50)

    tnved_code = models.CharField(max_length=50)
    title = models.TextField()
    confidence = models.FloatField()
    reasoning = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)


class FinalResult(models.Model):
    components = models.JSONField(default=list, blank=True)
    request = models.OneToOneField(
        ProductRequest,
        on_delete=models.CASCADE,
        related_name='final'
    )

    classification_date = models.DateField(null=True, blank=True)
    recommended_code = models.CharField(max_length=50)
    confidence = models.FloatField()
    supported_by = models.JSONField(default=list)
    reasoning = models.TextField()

    created_at = models.DateTimeField(auto_now_add=True)

    vat = models.CharField(
    max_length=20,
    blank=True
    )

    duty = models.CharField(
        max_length=20,
        blank=True
    )

class Profile(models.Model):

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    def __str__(self):
        return self.user.username

class RateLimitBucket(models.Model):
    key = models.CharField(
        max_length=64,
        unique=True
    )

    window_started_at = models.DateTimeField(
        db_index=True
    )

    request_count = models.PositiveIntegerField(
        default=0
    )

    def __str__(self):
        return self.key
