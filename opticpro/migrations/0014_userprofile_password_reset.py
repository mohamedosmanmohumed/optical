from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('opticpro', '0013_opticalreceipt_item_price'),
    ]

    operations = [
        migrations.AddField(
            model_name='userprofile',
            name='password_reset_code',
            field=models.CharField(blank=True, max_length=6, null=True),
        ),
        migrations.AddField(
            model_name='userprofile',
            name='password_reset_expires',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
