from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("api", "0011_productrequest_marketplace_tnved"),
    ]

    operations = [
        migrations.AddField(
            model_name="finalresult",
            name="classification_date",
            field=models.DateField(blank=True, null=True),
        ),
    ]
