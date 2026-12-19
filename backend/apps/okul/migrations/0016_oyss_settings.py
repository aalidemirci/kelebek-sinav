from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('okul', '0015_proximity_mode'),
    ]

    operations = [
        migrations.AddField(
            model_name='schoolconfig',
            name='oyss_settings',
            field=models.JSONField(blank=True, default=dict, verbose_name='OYSS ayarları'),
        ),
    ]
