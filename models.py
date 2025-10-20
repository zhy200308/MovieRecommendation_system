import sqlite3
import pandas as pd
import requests
from bs4 import BeautifulSoup
import time

DATABASE = 'movies.db'


def init_db():
    """
    初始化数据库：
    1. 判断关键表（如 users 表）是否存在，如果存在则认为数据库已初始化，不再重复创建和导入数据；
    2. 否则，创建用户、用户偏好、电影和电影轮播图表；
    3. 并尝试从 Excel 文件导入豆瓣电影Top250数据（若文件存在），防止重复导入。
    """
    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()

    # 判断关键表是否存在
    # c.execute("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='users'")
    # if c.fetchone()[0] == 1:
    #     print("数据库已初始化，跳过创建和数据导入。")
    #     conn.close()
    #     return

    # 创建用户表
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            avatar_url TEXT DEFAULT '/static/img/default_avatar.jpg',
            nickname TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 创建用户偏好表（不设置外键）
    c.execute('''
        CREATE TABLE IF NOT EXISTS user_preferences (
            user_id INTEGER PRIMARY KEY,
            favorite_genre TEXT,
            favorite_actor TEXT,
            favorite_director TEXT,
            min_rating REAL,
            min_year INTEGER,
            max_year INTEGER
        )
    ''')

    # 创建电影表，并为 (title, year) 建立唯一索引，避免重复导入
    c.execute('''
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            foreign_title TEXT,
            leixing TEXT,
            year INTEGER,
            director TEXT,
            rating REAL,
            country TEXT,
            actor TEXT,
            review_count INTEGER,
            description TEXT,
            info TEXT,
            image_url TEXT
        )
    ''')
    c.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_movies_title_year
        ON movies(title, year)
    ''')

    # 创建电影轮播图表，包含 link 字段，用于存储播放链接
    c.execute('''
        CREATE TABLE IF NOT EXISTS movie_carousel (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            movie_id INTEGER,
            image_url TEXT,
            caption TEXT,
            link TEXT
        )
    ''')

    conn.commit()

    # —— 导入电影数据，防重复并打印重复电影 —— #
    try:
        df = pd.read_excel('豆瓣电影Top250.xls', sheet_name='豆瓣电影Top250')
    except FileNotFoundError:
        print("未找到 '豆瓣电影Top250.xls'，跳过电影数据导入。")
        conn.close()
        return
    except Exception as e:
        print(f"读取 Excel 失败：{e}")
        conn.close()
        return

    # 先查询已有 (title, year)
    c.execute("SELECT title, year FROM movies")
    existing = set(c.fetchall())

    movies_to_insert = []
    duplicates = []

    for _, row in df.iterrows():
        title = row['影片中文名']
        year = int(row['年份']) if pd.notna(row.get('年份')) else None
        key = (title, year)

        if key in existing:
            duplicates.append(key)
            continue

        foreign_title = row['影片外国名'] if pd.notna(row.get('影片外国名')) else None
        leixing = row['类型'] if pd.notna(row.get('类型')) else None
        director = row['导演'] if pd.notna(row.get('导演')) else "未知导演"
        rating = float(row['评分']) if pd.notna(row.get('评分')) else 0
        country = row['国家'] if pd.notna(row.get('国家')) else "未知国家"
        actor = row['主演'] if pd.notna(row.get('主演')) else "未知演员"
        review_count = int(row['评价数']) if pd.notna(row.get('评价数')) else 0
        description = row['概况'] if pd.notna(row.get('概况')) else "暂无描述"
        info = row['相关信息'] if pd.notna(row.get('相关信息')) else "暂无相关信息"
        image_url = row['图片链接'] if pd.notna(row.get('图片链接')) else None

        movies_to_insert.append((
            title, foreign_title, leixing, year, director,
            rating, country, actor, review_count, description, info, image_url
        ))
        existing.add(key)

    insert_sql = '''
          INSERT INTO movies
          (title, foreign_title, leixing, year, director,
           rating, country, actor, review_count, description, info, image_url)
          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      '''
    if movies_to_insert:
        c.executemany(insert_sql, movies_to_insert)
        conn.commit()

    inserted = len(movies_to_insert)
    skipped = len(duplicates)
    total = inserted + skipped

    print(f"尝试导入 {total} 条电影数据，成功插入 {inserted} 条，跳过 {skipped} 条重复数据。")
    if duplicates:
        print("以下为重复的电影（已跳过）：")
        for t, y in duplicates:
            print(f"- {t} ({y})")

    conn.close()


# 定义请求头，模拟浏览器访问
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/110.0.0.0 Safari/537.36"
    )
}


def get_full_url(url):
    """将以 '//' 开头的 URL 补全协议"""
    if url.startswith("//"):
        return "https:" + url
    return url


def scrape_carousel_data(url):
    """
    访问指定网址，爬取轮播图数据。
    取消爬取描述字段，仅获取链接和图片链接。
    返回一个字典列表，每个字典包含 "链接" 与 "图片链接" 键。
    """
    try:
        resp = requests.get(url, headers=HEADERS)
        if resp.status_code != 200:
            print(f"请求失败，状态码：{resp.status_code}")
            return []
    except Exception as e:
        print(f"请求异常: {e}")
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    carousel_div = soup.find("div", id="carousel_main")
    if not carousel_div:
        print("未找到轮播图容器")
        return []

    ul_tag = carousel_div.find("ul")
    if not ul_tag:
        print("未找到轮播图项的 <ul> 容器")
        return []

    data_list = []
    li_tags = ul_tag.find_all("li")
    for li in li_tags:
        a_tag = li.find("a")
        if not a_tag:
            continue
        link = a_tag.get("href", "").strip()
        link = get_full_url(link)
        img_tag = a_tag.find("img")
        if not img_tag:
            continue
        img_src = img_tag.get("src", "").strip()
        img_src = get_full_url(img_src)
        data_list.append({
            "链接": link,
            "图片链接": img_src
        })
    return data_list


def save_carousel_to_excel(data, output_file="1905_carousel.xlsx"):
    """
    将爬取到的轮播图数据保存到 Excel 文件中。
    """
    if not data:
        print("没有数据需要保存")
        return
    df = pd.DataFrame(data)
    df.to_excel(output_file, index=False)
    print(f"轮播图数据已保存至 {output_file}")


def import_carousel_from_excel(excel_file="1905_carousel.xlsx"):
    """
    从 Excel 文件中读取轮播图数据，并导入到 movie_carousel 数据表中。
    会对图片链接进行查重，避免重复导入相同的轮播图数据。
    movie_id 设置为 None，caption 置为空字符串。
    """
    try:
        df = pd.read_excel(excel_file)
    except Exception as e:
        print(f"读取 Excel 文件失败: {e}")
        return

    conn = sqlite3.connect(DATABASE)
    c = conn.cursor()

    try:
        # 获取数据库中已存在的图片链接
        c.execute('SELECT image_url FROM movie_carousel')
        existing_images = {row[0] for row in c.fetchall()}

        # 过滤出新的轮播图数据
        carousel_data = []
        skipped_count = 0
        for _, row in df.iterrows():
            movie_id = None
            image_url = row.get("图片链接")
            link = row.get("链接")
            caption = ""

            # 检查图片链接是否已存在
            if image_url in existing_images:
                skipped_count += 1
                continue

            carousel_data.append((movie_id, image_url, caption, link))

        if carousel_data:
            c.executemany('''
                INSERT INTO movie_carousel (movie_id, image_url, caption, link)
                VALUES (?, ?, ?, ?)
            ''', carousel_data)
            conn.commit()
            print(f"成功导入 {len(carousel_data)} 条新的轮播图数据到数据库")

        if skipped_count > 0:
            print(f"跳过 {skipped_count} 条重复的轮播图数据")

    except Exception as e:
        print(f"导入数据失败: {e}")
    finally:
        conn.close()


def scrape_and_import_carousel_data():
    """
    封装爬取轮播图数据、保存到 Excel，再导入数据库的完整流程。
    """
    url = "https://vip.1905.com/"
    print(f"正在访问：{url}")
    data = scrape_carousel_data(url)
    if not data:
        print("未爬取到任何轮播图数据")
        return
    time.sleep(1)
    output_file = "1905_carousel.xlsx"
    save_carousel_to_excel(data, output_file)
    import_carousel_from_excel(output_file)


if __name__ == '__main__':
    init_db()
    scrape_and_import_carousel_data()
