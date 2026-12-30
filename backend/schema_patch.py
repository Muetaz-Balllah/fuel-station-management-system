"""Add columns that create_all will not alter onto an existing SQLite file."""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def apply_schema_updates(engine: Engine) -> None:
    """Bring an existing database in line with the current models.

    Local development uses SQLite. Render uses Neon PostgreSQL, and create_all
    does not alter tables that already exist.
    """
    if str(engine.url).startswith("sqlite"):
        apply_sqlite_patches(engine)
        ensure_asset_archive(engine)
        return
    _migrate_user_role_postgres(engine)
    drop_copied_meter_columns(engine)
    ensure_asset_archive(engine)


def apply_sqlite_patches(engine: Engine) -> None:
    if not str(engine.url).startswith("sqlite"):
        return
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    patches = [
        ("suppliers", "logo_url", "ALTER TABLE suppliers ADD COLUMN logo_url VARCHAR(300)"),
        ("users", "photo_url", "ALTER TABLE users ADD COLUMN photo_url VARCHAR(300)"),
        ("shift_duties", "rostered_user_id", "ALTER TABLE shift_duties ADD COLUMN rostered_user_id VARCHAR(36)"),
        ("shift_templates", "business_date", "ALTER TABLE shift_templates ADD COLUMN business_date DATE"),
    ]
    with engine.begin() as conn:
        for table, column, ddl in patches:
            if table not in tables:
                continue
            names = {col["name"] for col in inspector.get_columns(table)}
            if column not in names:
                conn.execute(text(ddl))
    _migrate_user_role(engine)
    drop_copied_meter_columns(engine)


def ensure_asset_archive(engine: Engine) -> None:
    """Keep deleted tanks, pumps, and nozzles for history while hiding them from operations."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    dialect = engine.dialect.name
    columns = {
        "tanks": "ALTER TABLE tanks ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT FALSE",
        "pumps": "ALTER TABLE pumps ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT FALSE",
        "nozzles": "ALTER TABLE nozzles ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT FALSE",
    }
    if dialect == "sqlite":
        columns = {
            "tanks": "ALTER TABLE tanks ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT 0",
            "pumps": "ALTER TABLE pumps ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT 0",
            "nozzles": "ALTER TABLE nozzles ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT 0",
        }
    with engine.begin() as conn:
        for table, ddl in columns.items():
            if table not in tables:
                continue
            names = {col["name"] for col in inspector.get_columns(table)}
            if "is_deleted" not in names:
                conn.execute(text(ddl))
    if dialect == "sqlite":
        _rebuild_sqlite_asset_uniques(engine)
    else:
        _replace_asset_uniques_postgres(engine)
    _create_active_asset_indexes(engine)


def _create_active_asset_indexes(engine: Engine) -> None:
    statements = [
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_tanks_station_code_active ON tanks (station_id, code) WHERE is_deleted = FALSE",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_pumps_station_code_active ON pumps (station_id, code) WHERE is_deleted = FALSE",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_pumps_tank_id_active ON pumps (tank_id) WHERE is_deleted = FALSE",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_nozzles_pump_code_active ON nozzles (pump_id, code) WHERE is_deleted = FALSE",
    ]
    if engine.dialect.name == "sqlite":
        statements = [item.replace("FALSE", "0") for item in statements]
    with engine.begin() as conn:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        for statement in statements:
            table = statement.split(" ON ", 1)[1].split(" ", 1)[0]
            if table in tables:
                conn.execute(text(statement))


def _replace_asset_uniques_postgres(engine: Engine) -> None:
    wanted = {
        "tanks": {("station_id", "code")},
        "pumps": {("station_id", "code"), ("tank_id",)},
        "nozzles": {("pump_id", "code")},
    }
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, column_sets in wanted.items():
            if table not in tables:
                continue
            for constraint in inspector.get_unique_constraints(table):
                name = constraint.get("name")
                cols = tuple(constraint.get("column_names") or [])
                if name and cols in column_sets:
                    conn.execute(text(f'ALTER TABLE {table} DROP CONSTRAINT IF EXISTS "{name}"'))
            for index in inspector.get_indexes(table):
                name = index.get("name")
                cols = tuple(index.get("column_names") or [])
                if (
                    name
                    and index.get("unique")
                    and cols in column_sets
                    and not str(name).endswith("_active")
                ):
                    conn.execute(text(f'DROP INDEX IF EXISTS "{name}"'))
        if "pumps" in tables:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_pumps_tank_id ON pumps (tank_id)"))


def _rebuild_sqlite_asset_uniques(engine: Engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    rebuilds = []
    if "tanks" in tables and _sqlite_has_blocking_unique(engine, "tanks"):
        rebuilds.append(
            (
                "tanks",
                """
                CREATE TABLE tanks_archive (
                    id CHAR(32) NOT NULL PRIMARY KEY,
                    station_id CHAR(32) NOT NULL,
                    product_id CHAR(32) NOT NULL,
                    code VARCHAR(32) NOT NULL,
                    name VARCHAR(200) NOT NULL,
                    capacity_liters NUMERIC(14, 3) NOT NULL,
                    current_liters NUMERIC(14, 3) NOT NULL,
                    critical_percent INTEGER NOT NULL,
                    warning_percent INTEGER NOT NULL,
                    is_active BOOLEAN NOT NULL,
                    is_deleted BOOLEAN NOT NULL DEFAULT 0,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    FOREIGN KEY(station_id) REFERENCES stations (id),
                    FOREIGN KEY(product_id) REFERENCES fuel_products (id)
                )
                """,
                """
                INSERT INTO tanks_archive (
                    id, station_id, product_id, code, name, capacity_liters, current_liters,
                    critical_percent, warning_percent, is_active, is_deleted, created_at, updated_at
                )
                SELECT id, station_id, product_id, code, name, capacity_liters, current_liters,
                    critical_percent, warning_percent, is_active, COALESCE(is_deleted, 0), created_at, updated_at
                FROM tanks
                """,
                [
                    "CREATE INDEX IF NOT EXISTS ix_tanks_station_id ON tanks (station_id)",
                    "CREATE INDEX IF NOT EXISTS ix_tanks_product_id ON tanks (product_id)",
                ],
            )
        )
    if "pumps" in tables and _sqlite_has_blocking_unique(engine, "pumps"):
        rebuilds.append(
            (
                "pumps",
                """
                CREATE TABLE pumps_archive (
                    id CHAR(32) NOT NULL PRIMARY KEY,
                    station_id CHAR(32) NOT NULL,
                    tank_id CHAR(32) NOT NULL,
                    code VARCHAR(32) NOT NULL,
                    name VARCHAR(200) NOT NULL,
                    status VARCHAR(32) NOT NULL,
                    is_deleted BOOLEAN NOT NULL DEFAULT 0,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    FOREIGN KEY(station_id) REFERENCES stations (id),
                    FOREIGN KEY(tank_id) REFERENCES tanks (id)
                )
                """,
                """
                INSERT INTO pumps_archive (
                    id, station_id, tank_id, code, name, status, is_deleted, created_at, updated_at
                )
                SELECT id, station_id, tank_id, code, name, status, COALESCE(is_deleted, 0), created_at, updated_at
                FROM pumps
                """,
                [
                    "CREATE INDEX IF NOT EXISTS ix_pumps_station_id ON pumps (station_id)",
                    "CREATE INDEX IF NOT EXISTS ix_pumps_tank_id ON pumps (tank_id)",
                ],
            )
        )
    if "nozzles" in tables and _sqlite_has_blocking_unique(engine, "nozzles"):
        rebuilds.append(
            (
                "nozzles",
                """
                CREATE TABLE nozzles_archive (
                    id CHAR(32) NOT NULL PRIMARY KEY,
                    station_id CHAR(32) NOT NULL,
                    pump_id CHAR(32) NOT NULL,
                    code VARCHAR(32) NOT NULL,
                    label VARCHAR(80) NOT NULL,
                    status VARCHAR(32) NOT NULL,
                    current_meter NUMERIC(16, 3) NOT NULL,
                    is_deleted BOOLEAN NOT NULL DEFAULT 0,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    FOREIGN KEY(station_id) REFERENCES stations (id),
                    FOREIGN KEY(pump_id) REFERENCES pumps (id)
                )
                """,
                """
                INSERT INTO nozzles_archive (
                    id, station_id, pump_id, code, label, status, current_meter, is_deleted, created_at, updated_at
                )
                SELECT id, station_id, pump_id, code, label, status, current_meter, COALESCE(is_deleted, 0), created_at, updated_at
                FROM nozzles
                """,
                [
                    "CREATE INDEX IF NOT EXISTS ix_nozzles_station_id ON nozzles (station_id)",
                    "CREATE INDEX IF NOT EXISTS ix_nozzles_pump_id ON nozzles (pump_id)",
                ],
            )
        )
    if not rebuilds:
        return
    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        for table, create_sql, copy_sql, indexes in rebuilds:
            cursor.execute(f"DROP TABLE IF EXISTS {table}_archive")
            cursor.execute(create_sql)
            cursor.execute(copy_sql)
            cursor.execute(f"DROP TABLE {table}")
            cursor.execute(f"ALTER TABLE {table}_archive RENAME TO {table}")
            for index_sql in indexes:
                cursor.execute(index_sql)
        cursor.execute("PRAGMA foreign_keys=ON")
        raw.commit()
    finally:
        raw.close()


def _sqlite_has_blocking_unique(engine: Engine, table: str) -> bool:
    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        rows = cursor.execute(f"PRAGMA index_list({table})").fetchall()
        for row in rows:
            name = row[1]
            unique = row[2]
            origin = row[3] if len(row) > 3 else ""
            if unique and origin != "pk" and not str(name).endswith("_active"):
                return True
        return False
    finally:
        raw.close()


def drop_copied_meter_columns(engine: Engine) -> None:
    """The correction log is nozzle_meter_adjustments. These reading columns copied it."""
    inspector = inspect(engine)
    if "shift_readings" not in set(inspector.get_table_names()):
        return
    names = {col["name"] for col in inspector.get_columns("shift_readings")}
    extras = [
        name
        for name in ("meter_adjusted", "previous_meter", "meter_reason", "adjusted_by")
        if name in names
    ]
    if not extras:
        return
    with engine.begin() as conn:
        for name in extras:
            conn.execute(text(f"ALTER TABLE shift_readings DROP COLUMN {name}"))


def _migrate_user_role(engine: Engine) -> None:
    inspector = inspect(engine)
    if "users" not in set(inspector.get_table_names()):
        return
    columns = inspector.get_columns("users")
    names = {col["name"] for col in columns}
    if "role_id" not in names:
        return
    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        cursor.execute("PRAGMA foreign_keys=OFF")
        if "role" not in names:
            cursor.execute("ALTER TABLE users ADD COLUMN role VARCHAR(32)")
        if "roles" in set(inspector.get_table_names()):
            cursor.execute(
                """
                UPDATE users
                SET role = (
                    SELECT roles.code FROM roles WHERE roles.id = users.role_id
                )
                WHERE role IS NULL OR role = ''
                """
            )
        cursor.execute(
            """
            UPDATE users
            SET role = 'operator'
            WHERE role IS NULL OR role = '' OR role = 'system_admin'
            """
        )
        kept = [col["name"] for col in columns if col["name"] != "role_id"]
        if "role" not in kept:
            kept.append("role")
        column_sql = ", ".join(kept)
        cursor.execute(
            f"""
            CREATE TABLE users_role_migrated (
                id VARCHAR(36) NOT NULL PRIMARY KEY,
                station_id VARCHAR(36) NOT NULL,
                role VARCHAR(32) NOT NULL,
                employee_code VARCHAR(32) NOT NULL,
                full_name VARCHAR(200) NOT NULL,
                username VARCHAR(64) NOT NULL,
                email VARCHAR(200),
                password_hash VARCHAR(255) NOT NULL,
                job_title VARCHAR(120) NOT NULL DEFAULT '',
                photo_url VARCHAR(300),
                is_active BOOLEAN NOT NULL DEFAULT 1,
                is_maintenance BOOLEAN NOT NULL DEFAULT 0,
                failed_login_count INTEGER NOT NULL DEFAULT 0,
                locked_until DATETIME,
                last_login_at DATETIME,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
        cursor.execute(
            f"""
            INSERT INTO users_role_migrated ({column_sql})
            SELECT {column_sql} FROM users
            """
        )
        cursor.execute("DROP TABLE users")
        cursor.execute("ALTER TABLE users_role_migrated RENAME TO users")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_station_username ON users (station_id, username)")
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_station_employee_code ON users (station_id, employee_code)"
        )
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_station_id ON users (station_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_role ON users (role)")
        cursor.execute("CREATE INDEX IF NOT EXISTS ix_users_username ON users (username)")
        cursor.execute("DROP TABLE IF EXISTS role_permissions")
        cursor.execute("DROP TABLE IF EXISTS permissions")
        cursor.execute("DROP TABLE IF EXISTS roles")
        cursor.execute("PRAGMA foreign_keys=ON")
        raw.commit()
    finally:
        raw.close()


def _migrate_user_role_postgres(engine: Engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "users" not in tables:
        return
    names = {col["name"] for col in inspector.get_columns("users")}
    role_code = "code" in {
        col["name"] for col in inspector.get_columns("roles")
    } if "roles" in tables else False
    with engine.begin() as conn:
        if "role" not in names:
            conn.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(32)"))
        if "role_id" in names and role_code:
            conn.execute(
                text(
                    """
                    UPDATE users AS u
                    SET role = r.code
                    FROM roles AS r
                    WHERE u.role_id = r.id
                      AND (u.role IS NULL OR btrim(u.role) = '')
                    """
                )
            )
        conn.execute(
            text(
                """
                UPDATE users
                SET role = 'operator'
                WHERE role IS NULL OR btrim(role) = '' OR role = 'system_admin'
                """
            )
        )
        if "role_id" in names:
            conn.execute(
                text(
                    """
                    DO $$
                    DECLARE constraint_row record;
                    BEGIN
                      FOR constraint_row IN
                        SELECT c.conname
                        FROM pg_constraint c
                        JOIN pg_class t ON t.oid = c.conrelid
                        JOIN pg_attribute a
                          ON a.attrelid = t.oid AND a.attnum = ANY (c.conkey)
                        WHERE t.relname = 'users'
                          AND a.attname = 'role_id'
                      LOOP
                        EXECUTE format(
                          'ALTER TABLE users DROP CONSTRAINT %I',
                          constraint_row.conname
                        );
                      END LOOP;
                    END $$;
                    """
                )
            )
            conn.execute(text("ALTER TABLE users DROP COLUMN IF EXISTS role_id"))
        conn.execute(text("ALTER TABLE users ALTER COLUMN role SET NOT NULL"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_role ON users (role)"))
        for table in ("role_permissions", "permissions", "roles"):
            conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
