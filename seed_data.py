
from database import get_connection, create_tables


def seed_data():
    create_tables()

    conn = get_connection()
    cursor = conn.cursor()

    # Demo factory records
    factories = [
        ("FACTORY-001", "Automobile Manufacturing Plant", "Belagavi"),
        ("FACTORY-002", "Steel Manufacturing Plant", "Hubballi"),
        ("FACTORY-003", "Electronics Manufacturing Plant", "Bengaluru")
    ]

    cursor.executemany("""
        INSERT OR IGNORE INTO factories
        (factory_code, name, location)
        VALUES (?, ?, ?)
    """, factories)

    # Demo machine records
    machines = [
        ("MACHINE-001", "Industrial Motor", "FACTORY-001", "operational"),
        ("MACHINE-002", "Hydraulic Press", "FACTORY-001", "maintenance"),
        ("MACHINE-003", "Steel Rolling Machine", "FACTORY-002", "operational"),
        ("MACHINE-004", "Industrial Furnace", "FACTORY-002", "idle"),
        ("MACHINE-005", "Circuit Assembly Machine", "FACTORY-003", "operational")
    ]

    cursor.executemany("""
        INSERT OR IGNORE INTO machines
        (machine_code, name, factory_code, status)
        VALUES (?, ?, ?, ?)
    """, machines)

    conn.commit()

    print("Demo factory data seeded successfully!")

    # Display factories
    print("\nFACTORIES:")
    cursor.execute("SELECT * FROM factories")

    for factory in cursor.fetchall():
        print(dict(factory))

    # Display machines
    print("\nMACHINES:")
    cursor.execute("SELECT * FROM machines")

    for machine in cursor.fetchall():
        print(dict(machine))

    conn.close()


if __name__ == "__main__":
    seed_data()
