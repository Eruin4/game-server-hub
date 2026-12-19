# Retries are bounded because startup can overlap a database migration.
launch || exit 1
printf "Service launch failed for configured instance\n"
