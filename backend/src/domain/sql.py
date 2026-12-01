from sqlalchemy import text


COLUMNS = "bay, cable, meters, seal"


def sql_differences(connection, payload):
    tables = {"dispatch": payload.dispatch, "receipt": payload.receipt}
    for table, records in tables.items():
        connection.exec_driver_sql(
            f"CREATE TEMP TABLE {table} (bay text, cable text, meters integer, seal text) ON COMMIT DROP"
        )
        if records:
            connection.execute(
                text(f"INSERT INTO {table} ({COLUMNS}) VALUES (:bay, :cable, :meters, :seal)"),
                [record.model_dump() for record in records],
            )
    def subtract(left, right):
        return connection.exec_driver_sql(
            f"SELECT {COLUMNS} FROM {left} EXCEPT ALL SELECT {COLUMNS} FROM {right}"
        ).all()
    return subtract("dispatch", "receipt"), subtract("receipt", "dispatch")
