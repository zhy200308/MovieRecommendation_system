import sqlite3
from datetime import datetime

def migrate_db():
    conn = sqlite3.connect('movies.db')
    c = conn.cursor()
    
    try:
        # 检查是否存在 created_at 列
        columns = c.execute("PRAGMA table_info(users)").fetchall()
        column_names = [col[1] for col in columns]
        
        if 'created_at' not in column_names:
            print("添加 created_at 列...")
            try:
                # 创建临时表
                c.execute('''CREATE TABLE users_temp (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL,
                    avatar_url TEXT DEFAULT '/static/img/default_avatar.jpg',
                    nickname TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )''')
                
                # 复制数据并设置创建时间为当前时间
                current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                c.execute('''INSERT INTO users_temp (id, username, password, avatar_url, nickname, created_at)
                           SELECT id, username, password, avatar_url, nickname, ? FROM users''',
                           (current_time,))
                
                # 删除旧表
                c.execute('DROP TABLE users')
                
                # 重命名新表
                c.execute('ALTER TABLE users_temp RENAME TO users')
                
                conn.commit()
                print("成功添加 created_at 列")
            except Exception as e:
                print(f"添加列时出错: {e}")
                conn.rollback()
    except Exception as e:
        print(f"迁移出错: {e}")
    finally:
        conn.close()

if __name__ == '__main__':
    migrate_db()