from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('restaurants', '0019_cancelar_sem_senha'),
    ]

    operations = [
        migrations.AddField(
            model_name='restaurant',
            name='pdv_layout',
            field=models.CharField(choices=[('restaurant', 'Restaurante'), ('market', 'Mercado')], default='restaurant', max_length=20),
        ),
    ]
