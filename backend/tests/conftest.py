import os

# Keep tests isolated from a developer's persistent local demo database.
os.environ["DATABASE_URL"] = "sqlite:///./spectrum_test.db"
