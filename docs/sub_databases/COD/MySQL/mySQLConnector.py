"""
Author: Vamsee Achanta
Date Updated: 2018-04-10
Objective: mySQL connection (using python)
Outputs: connection & cursor for further operations
Running Program:
python mySQLConnector.py --MySQLServerName="$MYSQL_HOST" --MySQLDatabaseName="$MYSQL_DATABASE" --MySQLUserName="$MYSQL_USER" --MySQLPassword="$MYSQL_PASSWORD"
Set the four MYSQL_* values from a private settings file kept outside the repository.
"""

import MySQLdb
from data_manager.argumentParseFunction import *

configData = argumentParseFunction()


db = MySQLdb.connect(
    host=configData.MySQLServerName[0],
    db=configData.MySQLDatabaseName[0],
    user=configData.MySQLUserName[0],
    passwd=configData.MySQLPassword[0],
)
cur = db.cursor()
print("db connection successful using MySQLdb")
