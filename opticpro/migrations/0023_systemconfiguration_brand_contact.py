from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('opticpro', '0022_prescription_prev_od_dv_axis_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='systemconfiguration',
            name='location',
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name='systemconfiguration',
            name='address',
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name='systemconfiguration',
            name='phone',
            field=models.CharField(blank=True, max_length=40),
        ),
        migrations.AddField(
            model_name='systemconfiguration',
            name='email',
            field=models.EmailField(blank=True, help_text='Public brand contact email shown on prescriptions', max_length=254, null=True),
        ),
    ]
