from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('libretto', '0067_restore_missing_foreign_keys'),
    ]

    operations = [
        migrations.RunSQL(
            sql='UPDATE libretto_oeuvre SET ambitus = NULL '
                'WHERE lower_inf(ambitus) AND upper_inf(ambitus)',
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
