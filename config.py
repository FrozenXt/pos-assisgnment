import os

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'mysecretkey')
    SQLALCHEMY_DATABASE_URI = 'postgresql://postgres:root@localhost:5432/posdb'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
