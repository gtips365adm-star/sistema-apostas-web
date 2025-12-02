#!/bin/bash
# Comando para iniciar o banco de dados (SQLAlchemy)
flask init-db
# Comando para iniciar o servidor web (Gunicorn)
gunicorn app:app