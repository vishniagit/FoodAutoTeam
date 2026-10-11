import os
from sqlalchemy import create_engine
from .database import migrate

if __name__=='__main__':
    engine=create_engine(os.getenv('DATABASE_URL','sqlite:///./slimteam.db'))
    migrate(engine)
    engine.dispose()
    print('Database migrated to current revision')
