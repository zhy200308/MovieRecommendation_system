import sqlite3

# 连接到数据库（如果文件不存在会自动创建）
conn = sqlite3.connect('movies.db')

# 创建游标对象
cursor = conn.cursor()

# 执行SQL查询（示例：获取所有表名）
cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
tables = cursor.fetchall()
print("Tables:", tables)

# 查询某个表的数据
cursor.execute("SELECT * FROM movies;")
rows = cursor.fetchall()

# 逐行打印数据
for row in rows:
    print(row)

# 关闭连接
conn.close()