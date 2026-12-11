from database import get_db_connection
from werkzeug.security import generate_password_hash

connection = get_db_connection()
cursor = connection.cursor(dictionary=True)

try:
    cursor.execute(
        "SELECT id, password_hash FROM users"
    )

    users = cursor.fetchall()

    migrated = 0

    for user in users:
        old_password = user["password_hash"]

        # Skip passwords that are already hashed
        if old_password.startswith("scrypt:") or old_password.startswith("pbkdf2:"):
            continue

        new_password = generate_password_hash(old_password)

        cursor.execute(
            """
            UPDATE users
            SET password_hash = %s
            WHERE id = %s
            """,
            (new_password, user["id"])
        )

        migrated += 1

    connection.commit()

    print(f"Migration successful! {migrated} passwords secured.")

except Exception as e:
    connection.rollback()
    print("Migration error:", e)

finally:
    cursor.close()
    connection.close()