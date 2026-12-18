from django.db import migrations, models


def lock_existing_non_default_rates(apps, schema_editor):
    OpticalReceipt = apps.get_model('opticpro', 'OpticalReceipt')
    # Receipts that already stored a real (non-default) rate keep that snapshot.
    OpticalReceipt.objects.exclude(exchange_rate=1).update(exchange_rate_locked=True)


class Migration(migrations.Migration):

    dependencies = [
        ('opticpro', '0018_opticalreceipt_exchange_rate_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='opticalreceipt',
            name='exchange_rate_locked',
            field=models.BooleanField(default=False, help_text='True after cashier save; later admin rate changes do not overwrite this receipt'),
        ),
        migrations.RunPython(lock_existing_non_default_rates, migrations.RunPython.noop),
    ]
