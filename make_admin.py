
from database import get_connection

username = "admin1"

conn = get_connection()
cursor = conn.cursor()

cursor.execute(
    "UPDATE users SET role = ? WHERE username = ?",
    ("admin", username)
)

conn.commit()

if cursor.rowcount == 1:
    print(f"{username} is now an admin!")
else:
    print("User not found!")

conn.close()
