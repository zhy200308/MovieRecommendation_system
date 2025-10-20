# auther    zhy
# create_time 2025-04-26
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, send_file, flash, abort
import sqlite3
import pandas as pd
import time
from models import init_db, scrape_and_import_carousel_data
import requests
from io import BytesIO
import os
from werkzeug.utils import secure_filename
from datetime import datetime
import threading
import uuid

from collections import defaultdict, Counter
import numpy as np

app = Flask(__name__)
app.secret_key = 'your_secret_key_123'

# 添加图片缓存目录
CACHE_DIR = 'static/img/cache'
if not os.path.exists(CACHE_DIR):
    os.makedirs(CACHE_DIR)

UPLOAD_FOLDER = 'static/uploads/avatars'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

# 确保上传目录存在
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# 数据库连接函数
def get_db_connection():
    conn = sqlite3.connect('movies.db')
    conn.row_factory = sqlite3.Row
    return conn


# 判断当前登录用户是否为 admin 用户
def is_admin():
    if 'user_id' not in session:
        return False
    conn = get_db_connection()
    user = conn.execute("SELECT username FROM users WHERE id = ?", (session['user_id'],)).fetchone()
    conn.close()
    return user and user['username'] == 'admin'


# 根据用户偏好生成推荐电影列表
def get_recommended_movies(preferences):
    """
    1. 初步筛选：匹配最低评分、电影类型（favorite_genre）和上映年份范围（min_year、max_year）。
    2. 若用户设置了喜欢的演员或导演，则在初步筛选结果中进一步过滤（忽略大小写，字段可能为空）。
    3. 最后按照电影评分（rating）降序排序，模拟协同过滤推荐。
    """
    conn = get_db_connection()
    params = []
    base_query = "SELECT * FROM movies WHERE rating >= ?"
    params.append(preferences.get('min_rating', 0))

    # 电影类型匹配
    favorite_genre = preferences.get('favorite_genre')
    if favorite_genre:
        base_query += " AND leixing LIKE ?"
        params.append(f"%{favorite_genre}%")

    # 上映年份范围筛选
    min_year = preferences.get('min_year')
    max_year = preferences.get('max_year')
    if min_year:
        base_query += " AND year >= ?"
        params.append(min_year)
    if max_year:
        base_query += " AND year <= ?"
        params.append(max_year)

    movies = conn.execute(base_query, params).fetchall()
    conn.close()

    # 如果用户设置了喜欢的演员或导演，则进一步筛选
    favorite_actor = preferences.get('favorite_actor')
    favorite_director = preferences.get('favorite_director')
    if favorite_actor or favorite_director:
        filtered_movies = []
        for movie in movies:
            actor_match = (favorite_actor and movie["actor"] and favorite_actor.lower() in movie["actor"].lower())
            director_match = (favorite_director and movie["director"] and favorite_director.lower() in movie[
                "director"].lower())
            if actor_match or director_match:
                filtered_movies.append(movie)
        if filtered_movies:
            movies = filtered_movies

    # 模拟协同过滤算法：根据电影评分降序排序
    recommended_movies = sorted(movies, key=lambda m: m["rating"], reverse=True)
    return recommended_movies


# 获取评分最高的电影
def get_top_rated_movies(page=1, per_page=12):  # 默认每页12个，显示3排
    conn = get_db_connection()
    try:
        # 获取总记录数
        total_count = conn.execute("""
            SELECT COUNT(*) as count 
            FROM movies 
            WHERE rating IS NOT NULL
        """).fetchone()['count']

        # 计算偏移量
        offset = (page - 1) * per_page

        # 获取当前页的电影数据
        movies = conn.execute("""
            SELECT * FROM movies 
            WHERE rating IS NOT NULL
            ORDER BY rating DESC 
            LIMIT ? OFFSET ?
        """, (per_page, offset)).fetchall()

        print(f"获取到 {len(movies)} 部高分电影，总共 {total_count} 部电影")

        return {
            'movies': movies,
            'total': total_count,
            'page': page,
            'per_page': per_page,
            'total_pages': (total_count + per_page - 1) // per_page
        }
    except Exception as e:
        print(f"获取高分电影时出错: {e}")
        return None
    finally:
        conn.close()


# 默认首页，跳转到 index 页面
@app.route('/')
def index():
    conn = get_db_connection()
    # 查询轮播图数据
    carousel_data = conn.execute("SELECT * FROM movie_carousel").fetchall()
    carousel = list(carousel_data)

    # 获取当前页码，未登录用户限制只能看第一页
    page = request.args.get('page', 1, type=int)
    if not session.get('user_id') and page > 1:
        return redirect(url_for('index', page=1))

    per_page = 12  # 每页显示12部电影（3排，每排4个）

    # 获取当前用户的用户名用于导航栏显示
    user_id = session.get('user_id')
    username = None
    if user_id:
        user = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        if user:
            username = user['username']

    # 根据用户登录状态决定显示的电影
    if user_id:
        # 用户已登录，获取个性化推荐
        preferences = conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user_id,)).fetchone()
        if preferences:
            preferences = dict(preferences)
        else:
            preferences = {
                'min_rating': 0,
                'favorite_genre': None,
                'favorite_actor': None,
                'favorite_director': None,
                'min_year': None,
                'max_year': None
            }
        recommended = get_recommended_movies(preferences)
        movies_data = {
            'movies': recommended[(page - 1) * per_page:page * per_page],
            'total': len(recommended),
            'page': page,
            'per_page': per_page,
            'total_pages': (len(recommended) + per_page - 1) // per_page
        }
        section_title = "我的推荐"
    else:
        # 用户未登录，显示评分最高的电影
        movies_data = get_top_rated_movies(page, per_page)
        section_title = "高分电影"

    conn.close()

    return render_template("index.html",
                           carousel=carousel,
                           movies=movies_data['movies'],
                           page=movies_data['page'],
                           total_pages=movies_data['total_pages'],
                           username=username,
                           section_title=section_title,
                           is_logged_in=bool(user_id))


# 用户注册路由
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        nickname = request.form.get('nickname')
        avatar_url = request.form.get('avatar_url', '/static/img/default_avatar.jpg')

        if not username or not password:
            return '请填写完整的注册信息'

        conn = get_db_connection()
        try:
            # 检查用户名是否已存在
            existing_user = conn.execute(
                "SELECT 1 FROM users WHERE username = ?",
                (username,)
            ).fetchone()

            if existing_user:
                return '用户名已被注册'

            # 创建新用户
            result = conn.execute(
                "INSERT INTO users (username, password, nickname, avatar_url) VALUES (?, ?, ?, ?)",
                (username, password, nickname, avatar_url)
            )
            conn.commit()

            # 获取新用户的ID，但不存入session
            new_user_id = result.lastrowid

            # 返回重定向URL而不是直接重定向
            return url_for('preferences', new_user=new_user_id)
        except Exception as e:
            return f"注册失败：{str(e)}"
        finally:
            conn.close()

    return render_template('register.html')


@app.route('/dashboard')
def dashboard():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 统一定义“高分”标准
    HIGH_SCORE_THRESHOLD = 9.0

    # 1) 顶部卡片
    total_movies = cursor.execute(
        "SELECT COUNT(*) AS total FROM movies"
    ).fetchone()["total"]
    average_rating = cursor.execute(
        "SELECT AVG(rating) AS avg_rating FROM movies"
    ).fetchone()["avg_rating"]
    top_movie = cursor.execute(
        "SELECT title, rating FROM movies ORDER BY rating DESC LIMIT 1"
    ).fetchone()
    bottom_movie = cursor.execute(
        "SELECT title, rating FROM movies ORDER BY rating ASC LIMIT 1"
    ).fetchone()

    # 2) 柱状图：各年份数量
    cursor.execute(
        "SELECT year, COUNT(*) AS count FROM movies GROUP BY year ORDER BY year"
    )
    bar_rows = cursor.fetchall()
    bar_years = [r["year"] for r in bar_rows]
    bar_counts = [r["count"] for r in bar_rows]

    # 3) 折线图：高分趋势（>= HIGH_SCORE_THRESHOLD）
    cursor.execute(
        "SELECT year, COUNT(*) AS count "
        "FROM movies "
        "WHERE rating >= ? "
        "GROUP BY year ORDER BY year",
        (HIGH_SCORE_THRESHOLD,)
    )
    high_rows = cursor.fetchall()
    high_years = [r["year"] for r in high_rows]
    high_counts = [r["count"] for r in high_rows]

    # 4) 漏斗图：评论数 Top10
    cursor.execute(
        "SELECT title, year, review_count "
        "FROM movies "
        "ORDER BY review_count DESC LIMIT 10"
    )
    funnel_rows = cursor.fetchall()
    funnel_labels = [
        f"{idx + 1} {r['title']} ({r['year']})"
        for idx, r in enumerate(funnel_rows)
    ]
    funnel_data = [r["review_count"] for r in funnel_rows]

    # 5) 散点图：评分 vs 评价人数
    cursor.execute("""
        SELECT rating, review_count
        FROM movies
        WHERE rating IS NOT NULL AND review_count IS NOT NULL
        LIMIT 100
    """)
    scatter_raw = cursor.fetchall()
    scatter_points = [{"x": r["rating"], "y": r["review_count"]} for r in scatter_raw]

    # 6) 直方图：评分分布（小数点一位）
    cursor.execute("""
        SELECT ROUND(rating,1) AS rating_bin, COUNT(*) AS count
        FROM movies
        GROUP BY rating_bin
        ORDER BY rating_bin
    """)
    hist_rows = cursor.fetchall()
    histogram_labels = [r["rating_bin"] for r in hist_rows]
    histogram_counts = [r["count"] for r in hist_rows]

    # 8) 饼图/环形图：类型拆分 & 统计
    filter_regions = {
        "中国", "中国大陆", "中国香港", "台湾", "美国", "英国", "法国", "德国", "意大利",
        "日本", "韩国", "印度", "西班牙", "俄罗斯", "加拿大", "澳大利亚", "卡塔尔",
        "奥地利", "墨西哥", "匈牙利", "瑞士", "瑞典", "塞浦路斯", "约旦", "巴西",
        "波兰", "新西兰", "捷克", "南非", "希腊"
    }
    cursor.execute("SELECT leixing, rating FROM movies")
    type_rows = cursor.fetchall()
    type_freq = defaultdict(int)
    type_sum = defaultdict(float)
    type_cnt = defaultdict(int)
    for r in type_rows:
        lt, rt = r["leixing"], r["rating"]
        if not lt: continue
        for t in set(lt.split()):
            if any(reg in t for reg in filter_regions): continue
            type_freq[t] += 1
            if rt is not None:
                type_sum[t] += rt
                type_cnt[t] += 1
    cleaned_genres = list(type_freq.keys())
    cleaned_genre_counts = list(type_freq.values())

    # 9) 雷达图：各类型平均评分
    radar_labels = []
    radar_values = []
    for g in cleaned_genres:
        cnt = type_cnt[g]
        avg = (type_sum[g] / cnt) if cnt > 0 else 0
        radar_labels.append(g)
        radar_values.append(round(avg, 2))

    # 3) 箱线图：评价人数分布（按类型分组）
    cursor.execute("SELECT leixing, review_count FROM movies WHERE review_count IS NOT NULL")
    box_raw = cursor.fetchall()

    # 按类型分组数据
    type_box_data = defaultdict(list)
    for r in box_raw:
        leixing = r["leixing"]
        if leixing:  # 确保类型不为空
            type_box_data[leixing].append(r["review_count"])

    # 生成每种类型对应的箱线数据
    boxplot_data = []
    for movie_type, review_counts in type_box_data.items():
        arr = np.array(review_counts)
        q1, median, q3 = np.percentile(arr, [25, 50, 75])
        min_v, max_v = arr.min(), arr.max()
        upper_limit = max_v * 1.1  # 扩展上限，使得可视化效果更好
        boxplot_data.append({
            "type": movie_type,  # 按类型显示
            "min": float(min_v),
            "q1": float(q1),
            "median": float(median),
            "q3": float(q3),
            "max": float(max_v),
            "upper_limit": float(upper_limit)
        })

    # 10) 桑基图
    cursor.execute("SELECT leixing, country FROM movies")
    sankey_rows = cursor.fetchall()
    sankey_cnt = defaultdict(int)
    for r in sankey_rows:
        lt, ct = r["leixing"], r["country"]
        if not lt or not ct: continue
        for t in set(lt.split()):
            if any(reg in t for reg in filter_regions): continue
            sankey_cnt[(t, ct)] += 1
    sankey_data = [{"from": k[0], "to": k[1], "weight": v} for k, v in sankey_cnt.items()]

    # 11) 词云1：片名 & 分级 & 高亮
    cursor.execute("SELECT title, rating FROM movies")
    titles_raw = cursor.fetchall()
    title_freq = Counter(r["title"] for r in titles_raw if r["title"])
    word_cloud_title_words = list(title_freq.keys())
    word_cloud_title_counts = list(title_freq.values())

    # 分级
    title_rating_map = {
        r["title"]: r["rating"] for r in titles_raw
        if r["title"] and r["rating"] is not None
    }
    word_cloud_title_level = []
    for t in word_cloud_title_words:
        rt = title_rating_map.get(t, 0)
        if rt >= 9.5:
            word_cloud_title_level.append(3)
        elif rt >= 9.0:
            word_cloud_title_level.append(2)
        elif rt >= 8.5:
            word_cloud_title_level.append(1)
        else:
            word_cloud_title_level.append(0)

    # 高亮：取阈值线上第一名示例
    cursor.execute(
        "SELECT title FROM movies WHERE rating >= ? ORDER BY rating DESC LIMIT 1",
        (HIGH_SCORE_THRESHOLD,)
    )
    top_one = cursor.fetchone()
    top_one_title = top_one["title"] if top_one else None
    word_cloud_title_is_high = [
        (t == top_one_title) for t in word_cloud_title_words
    ]

    # 12) 词云2：主演（过滤“未知演员”）
    cursor.execute("SELECT actor FROM movies")
    actors = []
    for r in cursor.fetchall():
        if r["actor"]:
            for a in r["actor"].split(','):
                n = a.strip()
                if n and n != "未知演员":
                    actors.append(n)
    actor_freq = Counter(actors)
    word_cloud_actor_words = list(actor_freq.keys())
    word_cloud_actor_counts = list(actor_freq.values())

    # 13) 词云3：导演 & 高分导演
    cursor.execute("SELECT director FROM movies")
    dirs = []
    for r in cursor.fetchall():
        if r["director"]:
            for d in r["director"].split(','):
                n = d.strip()
                if n and n != "未知导演":
                    dirs.append(n)
    director_freq = Counter(dirs)
    word_cloud_director_words = list(director_freq.keys())
    word_cloud_director_counts = list(director_freq.values())

    cursor.execute(
        "SELECT director FROM movies WHERE rating >= ?",
        (9.0,)
    )
    high_dirs = [n.strip()
                 for r in cursor.fetchall() if r["director"]
                 for n in r["director"].split(',')
                 if n.strip() != "未知导演"]
    word_cloud_high_director_words = list(set(high_dirs))

    # 14) 国家分布 & 地图
    cursor.execute("""SELECT country, COUNT(*) AS count
        FROM movies WHERE country IS NOT NULL AND TRIM(country) <> ''
        GROUP BY country""")
    country_rows = cursor.fetchall()
    country_labels = [r["country"] for r in country_rows]
    country_counts = [r["count"] for r in country_rows]
    cursor.execute(
        "SELECT country, title FROM movies "
        "WHERE country IS NOT NULL AND TRIM(country) <> ''"
    )
    cm = cursor.fetchall()
    country_movies = defaultdict(list)
    for r in cm:
        c, t = r["country"].strip(), r["title"] or ""
        if t:
            country_movies[c].append(t)
    for k in country_movies:
        country_movies[k] = country_movies[k][:5]

    # 15) 热力图
    cursor.execute("""SELECT ROUND(rating, 1) AS rating_bucket,
    CAST(review_count / 1000 AS INTEGER) * 1000 AS review_bucket,
    COUNT(*) AS count FROM movies
    WHERE rating IS NOT NULL AND review_count IS NOT NULL
    GROUP BY rating_bucket, review_bucket
    ORDER BY rating_bucket, review_bucket""")
    heatmap_data = [
        {
            "rating_bucket": r["rating_bucket"],
            "review_bucket": r["review_bucket"],
            "count": r["count"]
        }
        for r in cursor.fetchall()
    ]

    conn.close()

    return render_template(
        "dashboard.html",
        HIGH_SCORE_THRESHOLD=HIGH_SCORE_THRESHOLD,
        total_movies=total_movies,
        average_rating=average_rating,
        top_movie=top_movie,
        bottom_movie=bottom_movie,
        bar_years=bar_years,
        bar_counts=bar_counts,
        high_years=high_years,
        high_counts=high_counts,
        funnel_labels=funnel_labels,
        funnel_data=funnel_data,
        scatter_points=scatter_points,
        histogram_labels=histogram_labels,
        histogram_counts=histogram_counts,
        boxplot_data=boxplot_data,  # 传递箱线图数据
        genres=cleaned_genres,
        genre_counts=cleaned_genre_counts,
        radar_labels=radar_labels,
        radar_values=radar_values,
        sankey_data=sankey_data,
        word_cloud_title_words=word_cloud_title_words,
        word_cloud_title_counts=word_cloud_title_counts,
        word_cloud_title_level=word_cloud_title_level,
        word_cloud_title_is_high=word_cloud_title_is_high,
        word_cloud_actor_words=word_cloud_actor_words,
        word_cloud_actor_counts=word_cloud_actor_counts,
        word_cloud_director_words=word_cloud_director_words,
        word_cloud_director_counts=word_cloud_director_counts,
        word_cloud_high_director_words=word_cloud_high_director_words,
        country_labels=country_labels,
        country_counts=country_counts,
        country_movies=dict(country_movies),
        heatmap_data=heatmap_data
    )


# 用户登录路由
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')

        conn = get_db_connection()
        user = conn.execute(
            'SELECT * FROM users WHERE username = ? AND password = ?',
            (username, password)
        ).fetchone()
        conn.close()

        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['nickname'] = user['nickname']
            session['avatar_url'] = user['avatar_url']
            return redirect(url_for('index'))

        return "用户名或密码错误"

    return render_template('login.html')


# 用户偏好设置页面
@app.route('/preferences', methods=['GET'])
def preferences():
    new_user = request.args.get('new_user', type=int)
    user_id = session.get('user_id')

    if not user_id and not new_user:
        return redirect(url_for('login'))

    conn = get_db_connection()
    try:
        # 如果是新注册用户
        if new_user:
            user = conn.execute(
                "SELECT username FROM users WHERE id = ?",
                (new_user,)
            ).fetchone()
            if not user:
                return redirect(url_for('login'))
        else:
            user = conn.execute(
                "SELECT username FROM users WHERE id = ?",
                (user_id,)
            ).fetchone()

        # 获取用户当前的偏好设置
        user_prefs = None
        if user_id:  # 只有登录用户才查询现有偏好
            user_prefs = conn.execute("""
                SELECT * FROM user_preferences 
                WHERE user_id = ?
            """, (user_id,)).fetchone()

        # 如果没有设置过，使用默认值
        if not user_prefs:
            user_prefs = {
                'favorite_genre': '',
                'favorite_actor': '',
                'favorite_director': '',
                'min_rating': 7.0,
                'min_year': 1990,
                'max_year': 2024
            }

        return render_template('preference_form.html',
                               preferences=user_prefs,
                               username=user['username'] if user else None,
                               is_logged_in=bool(user_id),
                               is_new_user=bool(new_user),
                               new_user_id=new_user)
    finally:
        conn.close()


# 保存用户偏好设置
@app.route('/save_preferences', methods=['POST'])
def save_preferences():
    user_id = session.get('user_id')
    new_user = request.form.get('new_user_id', type=int)

    if not user_id and not new_user:
        flash('请先登录', 'error')
        return redirect(url_for('login'))

    # 使用实际的用户ID
    actual_user_id = user_id if user_id else new_user

    favorite_genre = request.form.get('favorite_genre')
    favorite_actor = request.form.get('favorite_actor')
    favorite_director = request.form.get('favorite_director')
    min_rating = request.form.get('min_rating', 0)
    min_year = request.form.get('min_year')
    max_year = request.form.get('max_year')

    try:
        min_year = int(min_year) if min_year else None
        max_year = int(max_year) if max_year else None
    except ValueError:
        flash('年份格式不正确', 'error')
        return redirect(url_for('preferences'))

    conn = get_db_connection()
    try:
        conn.execute('''INSERT OR REPLACE INTO user_preferences 
                        (user_id, favorite_genre, favorite_actor, favorite_director, min_rating, min_year, max_year)
                        VALUES (?, ?, ?, ?, ?, ?, ?)''',
                     (
                     actual_user_id, favorite_genre, favorite_actor, favorite_director, min_rating, min_year, max_year))
        conn.commit()

        # 根据是否是新用户返回不同的重定向
        if new_user:
            flash('偏好设置已保存，请登录', 'success')
            return redirect(url_for('login'))
        else:
            flash('偏好设置已保存', 'success')
            return redirect(url_for('index'))

    except Exception as e:
        flash(f'保存失败：{str(e)}', 'error')
        return redirect(url_for('preferences'))
    finally:
        conn.close()


# 根据用户偏好展示推荐电影（支持分页）
@app.route('/recommend')
def recommend():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    page = request.args.get('page', 1, type=int)
    per_page = 12  # 每页显示12部电影

    conn = get_db_connection()
    try:
        # 获取用户偏好
        preferences = conn.execute(
            "SELECT * FROM user_preferences WHERE user_id = ?",
            (session['user_id'],)
        ).fetchone()

        # 获取推荐电影
        movies = get_recommended_movies(dict(preferences) if preferences else {})

        # 计算分页
        total = len(movies)
        total_pages = (total + per_page - 1) // per_page
        start = (page - 1) * per_page
        end = start + per_page
        movies_page = movies[start:end]

        # 计算要显示的页码范围
        start_page = max(1, page - 2)
        end_page = min(total_pages, page + 2)
        page_range = list(range(start_page, end_page + 1))

        # 获取用户名
        user = conn.execute(
            "SELECT username FROM users WHERE id = ?",
            (session['user_id'],)
        ).fetchone()

        return render_template(
            "recommend.html",
            movies=movies_page,
            page=page,
            total_pages=total_pages,
            page_range=page_range,
            username=user['username'] if user else None
        )
    finally:
        conn.close()


@app.route('/api/register_upload_avatar', methods=['POST'])
def register_upload_avatar():
    if 'avatar' not in request.files:
        return jsonify({'success': False, 'message': '没有选择文件'})

    file = request.files['avatar']
    if file.filename == '':
        return jsonify({'success': False, 'message': '没有选择文件'})

    if file and allowed_file(file.filename):
        # 生成安全的文件名
        filename = secure_filename(f"avatar_{int(time.time())}_{file.filename}")
        filepath = os.path.join(UPLOAD_FOLDER, filename)

        try:
            # 保存文件到指定目录
            file.save(filepath)
            avatar_url = f'/static/uploads/avatars/{filename}'

            return jsonify({
                'success': True,
                'avatar_url': avatar_url
            })
        except Exception as e:
            return jsonify({
                'success': False,
                'message': f'文件保存失败：{str(e)}'
            })

    return jsonify({
        'success': False,
        'message': '不支持的文件类型'
    })


# 退出登录
@app.route('/logout')
def logout():
    session.pop('user_id', None)
    return redirect(url_for('index'))


# -------------------- 管理员专用路由 --------------------
def reload_movies_data():
    """
    重载电影数据：
      1. 清空 movies 表；
      2. 从 Excel 文件导入豆瓣电影 Top250 数据。
    """
    conn = get_db_connection()
    c = conn.cursor()
    try:
        c.execute("DELETE FROM movies")
        conn.commit()
    except Exception as e:
        conn.close()
        return f"删除旧电影数据失败: {e}"

    try:
        df = pd.read_excel('豆瓣电影Top250.xls', sheet_name='豆瓣电影Top250')
        movies_data = []
        for _, row in df.iterrows():
            title = row['影片中文名']
            foreign_title = row['影片外国名']
            leixing = row['类型']
            year = int(row['年份']) if pd.notna(row['年份']) else None
            director = row['导演'] if pd.notna(row['导演']) else "未知导演"
            rating = float(row['评分']) if pd.notna(row['评分']) else 0
            country = row['国家'] if pd.notna(row['国家']) else "未知国家"
            actor = row['主演'] if pd.notna(row['主演']) else "未知演员"
            review_count = int(row['评价数']) if pd.notna(row['评价数']) else 0
            description = row['概况'] if pd.notna(row['概况']) else "暂无描述"
            info = row['相关信息'] if pd.notna(row['相关信息']) else "暂无相关信息"
            image_url = row['图片链接'] if pd.notna(row['图片链接']) else None
            movies_data.append((title, foreign_title, leixing, year, director,
                                rating, country, actor, review_count, description, info, image_url))
        c.executemany('''INSERT INTO movies 
                         (title, foreign_title, leixing, year, director, rating, country, actor, review_count, description, info, image_url)
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', movies_data)
        conn.commit()
        msg = f"成功重载 {len(movies_data)} 条电影数据！"
    except Exception as e:
        msg = f"电影数据重载失败: {e}"
    finally:
        conn.close()
    return msg


@app.route('/admin/reload_movies')
def admin_reload_movies():
    if not is_admin():
        return "Unauthorized", 403
    result = reload_movies_data()
    return result


try:
    from models import scrape_and_import_carousel_data
except ImportError:
    def scrape_and_import_carousel_data():
        return "models.py 中未定义 scrape_and_import_carousel_data 函数"


@app.route('/admin/reload_carousel')
def admin_reload_carousel():
    if not is_admin():
        return "Unauthorized", 403
    try:
        result = scrape_and_import_carousel_data()
        return "轮播图数据重载成功！" if result is None else result
    except Exception as e:
        return f"轮播图数据重载失败: {e}"


@app.route('/admin/edit_users', methods=['GET', 'POST'])
def admin_edit_users():
    if not is_admin():
        return "Unauthorized", 403
    conn = get_db_connection()
    message = ""
    if request.method == 'POST':
        user_id = request.form.get('user_id')
        username = request.form.get('username')
        password = request.form.get('password')
        if user_id and username and password:
            try:
                conn.execute("UPDATE users SET username = ?, password = ? WHERE id = ?",
                             (username, password, user_id))
                conn.commit()
                message = "用户信息更新成功！"
            except Exception as e:
                message = f"更新失败: {e}"
        else:
            message = "缺少必要字段"
    users = conn.execute("SELECT * FROM users").fetchall()
    conn.close()
    return render_template("admin_edit_users.html", users=users, message=message)


@app.route('/carousel')
def get_carousel():
    conn = get_db_connection()
    carousel_data = conn.execute("SELECT * FROM movie_carousel").fetchall()
    conn.close()
    return render_template("carousel.html", carousel=carousel_data)


# 添加图片代理路由
@app.route('/image_proxy/<path:image_url>')
def image_proxy(image_url):
    # 生成缓存文件名
    import hashlib
    cache_filename = hashlib.md5(image_url.encode()).hexdigest() + '.jpg'
    cache_path = os.path.join(CACHE_DIR, cache_filename)

    # 如果缓存存在，直接返回缓存
    if os.path.exists(cache_path):
        return send_file(cache_path, mimetype='image/jpeg')

    try:
        # 设置请求头，模拟浏览器访问
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        response = requests.get(image_url, headers=headers)
        if response.status_code == 200:
            # 保存到缓存
            with open(cache_path, 'wb') as f:
                f.write(response.content)
            return send_file(BytesIO(response.content), mimetype='image/jpeg')
    except Exception as e:
        print(f"Error fetching image: {e}")

    # 如果获取失败，返回默认图片
    return send_file('static/img/default.jpg', mimetype='image/jpeg')


# 修改 get_movies API 中的图片 URL 处理
@app.route('/api/movies')
def get_movies():
    page = request.args.get('page', 1, type=int)
    per_page = 15

    user_id = session.get('user_id')
    print(f"当前用户ID: {user_id}")  # 添加日志

    try:
        if user_id:
            # 获取用户个性化推荐
            conn = get_db_connection()
            preferences = conn.execute(
                "SELECT * FROM user_preferences WHERE user_id = ?",
                (user_id,)
            ).fetchone()

            if preferences:
                preferences = dict(preferences)
            else:
                preferences = {
                    'min_rating': 0,
                    'favorite_genre': None,
                    'favorite_actor': None,
                    'favorite_director': None,
                    'min_year': None,
                    'max_year': None
                }
            movies = get_recommended_movies(preferences)
            print(f"获取到的电影数量: {len(movies)}")  # 添加日志
        else:
            print("用户未登录，获取高分电影")  # 添加日志
            movies = get_top_rated_movies()

        # 计算分页
        total = len(movies)
        total_pages = (total + per_page - 1) // per_page
        start = (page - 1) * per_page
        end = start + per_page

        # 修改图片URL处理
        movies_page = []
        for movie in movies[start:end]:
            image_url = movie['image_url']
            if image_url:
                proxy_url = url_for('image_proxy', image_url=image_url, _external=True)
            else:
                proxy_url = url_for('static', filename='img/default.jpg', _external=True)

            movies_page.append({
                'title': movie['title'],
                'rating': movie['rating'],
                'year': movie['year'],
                'description': movie['description'],
                'image_url': proxy_url
            })

        response_data = {
            'movies': movies_page,
            'current_page': page,
            'total_pages': total_pages
        }
        print(f"返回数据: {len(movies_page)} 部电影")  # 添加日志
        return jsonify(response_data)

    except Exception as e:
        print(f"API错误: {e}")  # 添加错误日志
        return jsonify({'error': str(e)}), 500


@app.route('/profile')
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db_connection()
    try:
        # 获取用户信息
        try:
            user = conn.execute(
                """SELECT id, username, nickname, avatar_url, 
                          strftime('%Y-%m-%d %H:%M:%S', created_at) as created_at
                   FROM users 
                   WHERE id = ?""",
                (session['user_id'],)
            ).fetchone()
        except sqlite3.OperationalError as e:
            if 'no such column: created_at' in str(e):
                # 如果 created_at 列不存在，使用当前时间
                current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                user = conn.execute(
                    """SELECT id, username, nickname, avatar_url,
                              ? as created_at
                       FROM users 
                       WHERE id = ?""",
                    (current_time, session['user_id'])
                ).fetchone()
            else:
                raise

        # 获取用户偏好设置
        preferences = conn.execute(
            "SELECT * FROM user_preferences WHERE user_id = ?",
            (session['user_id'],)
        ).fetchone()

        # 获取推荐电影数量
        if preferences:
            movies = get_recommended_movies(dict(preferences))
            movie_count = len(movies)
        else:
            movie_count = 0

        return render_template(
            'profile.html',
            user=user,
            username=user['username'],
            preferences=preferences,
            preferences_count=1 if preferences else 0,
            movie_count=movie_count,
            is_admin=(user['username'] == 'admin')
        )
    finally:
        conn.close()


@app.route('/update_profile', methods=['POST'])
def update_profile():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': '请先登录'})

    nickname = request.form.get('nickname')
    new_password = request.form.get('new_password')

    conn = get_db_connection()
    try:
        if new_password:
            conn.execute(
                "UPDATE users SET nickname = ?, password = ? WHERE id = ?",
                (nickname, new_password, session['user_id'])
            )
        else:
            conn.execute(
                "UPDATE users SET nickname = ? WHERE id = ?",
                (nickname, session['user_id'])
            )
        conn.commit()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()


@app.route('/api/upload_avatar', methods=['POST'])
def api_upload_avatar():
    if 'user_id' not in session:
        return jsonify({
            'success': False,
            'message': '请先登录'
        })

    if 'avatar' not in request.files:
        return jsonify({
            'success': False,
            'message': '没有选择文件'
        })

    file = request.files['avatar']
    if file.filename == '':
        return jsonify({
            'success': False,
            'message': '没有选择文件'
        })

    if file and allowed_file(file.filename):
        # 生成文件名
        filename = secure_filename(f"avatar_{int(time.time())}_{file.filename}")
        filepath = os.path.join(UPLOAD_FOLDER, filename)

        try:
            # 保存文件
            file.save(filepath)
            avatar_url = f'/static/uploads/avatars/{filename}'

            # 更新数据库中的头像URL
            conn = get_db_connection()
            conn.execute(
                "UPDATE users SET avatar_url = ? WHERE id = ?",
                (avatar_url, session['user_id'])
            )
            conn.commit()
            conn.close()

            # 更新session中的头像URL
            session['avatar_url'] = avatar_url

            return jsonify({
                'success': True,
                'avatar_url': avatar_url
            })
        except Exception as e:
            return jsonify({
                'success': False,
                'message': f'文件保存失败：{str(e)}'
            })

    return jsonify({
        'success': False,
        'message': '不支持的文件类型'
    })


# 在 app = Flask(__name__) 之后添加
@app.template_filter('datetime')
def format_datetime(value):
    """格式化日期时间"""
    if isinstance(value, str):
        try:
            dt = datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
        except ValueError:
            return value
    else:
        dt = value
    return dt.strftime('%Y年%m月%d日 %H:%M')


# 在 app = Flask(__name__) 之后添加
@app.context_processor
def utility_processor():
    def get_server_url():
        # 获取当前请求的 scheme 和 host
        if request.is_secure:
            scheme = 'https'
        else:
            scheme = 'http'
        return f"{scheme}://{request.host}"

    return dict(get_server_url=get_server_url)


# 存储任务进度
task_progress = defaultdict(lambda: {'progress': 0, 'status': 'pending'})


@app.route('/admin/start_task', methods=['POST'])
def admin_start_task():
    if not is_admin():
        return jsonify({
            'success': False,
            'message': '需要管理员权限'
        })

    task_type = request.form.get('task_type')
    if task_type not in ['movies', 'carousel']:
        return jsonify({
            'success': False,
            'message': '无效的任务类型'
        })

    task_id = str(uuid.uuid4())
    task_progress[task_id] = {
        'progress': 0,
        'status': 'running',
        'type': task_type
    }

    # 启动后台任务
    thread = threading.Thread(target=run_background_task, args=(task_id, task_type))
    thread.daemon = True
    thread.start()

    return jsonify({
        'success': True,
        'task_id': task_id
    })


@app.route('/admin/check_progress')
def admin_check_progress():
    if not is_admin():
        return jsonify({
            'success': False,
            'message': '需要管理员权限'
        })

    task_id = request.args.get('task_id')
    if not task_id or task_id not in task_progress:
        return jsonify({
            'success': False,
            'message': '任务不存在'
        })

    task = task_progress[task_id]
    return jsonify({
        'success': True,
        'progress': task['progress'],
        'status': task['status'],
        'reload': task['progress'] == 100
    })


def run_background_task(task_id, task_type):
    try:
        if task_type == 'movies':
            # 更新电影数据
            total_steps = 100  # 假设总共100步
            for i in range(total_steps):
                # 执行实际的更新操作
                time.sleep(0.1)  # 模拟耗时操作
                task_progress[task_id]['progress'] = int((i + 1) * 100 / total_steps)

        elif task_type == 'carousel':
            # 更新轮播图
            scrape_and_import_carousel_data()
            task_progress[task_id]['progress'] = 100

        task_progress[task_id]['status'] = 'completed'

    except Exception as e:
        task_progress[task_id]['status'] = 'error'
        print(f"Task error: {e}")


# 用户管理页面
@app.route('/admin/users')
def admin_users_list():
    if not is_admin():
        return redirect(url_for('login'))

    conn = get_db_connection()
    try:
        try:
            users = conn.execute('''
                SELECT id, username, nickname, avatar_url, 
                       COALESCE(datetime(created_at, 'localtime'), 
                               datetime('now', 'localtime')) as created_at 
                FROM users 
                ORDER BY id ASC
            ''').fetchall()
        except sqlite3.OperationalError as e:
            if 'no such column: created_at' in str(e):
                # 如果 created_at 列不存在，使用当前时间
                users = conn.execute('''
                    SELECT id, username, nickname, avatar_url,
                           datetime('now', 'localtime') as created_at
                    FROM users 
                    ORDER BY id ASC
                ''').fetchall()
            else:
                raise

        return render_template('admin_users.html', users=users)
    finally:
        conn.close()


# 编辑用户
@app.route('/admin/edit_user', methods=['POST'])
def admin_edit_user():
    if not is_admin():
        return jsonify({
            'success': False,
            'message': '需要管理员权限'
        })

    user_id = request.form.get('user_id')
    nickname = request.form.get('nickname')
    new_password = request.form.get('new_password')

    if not user_id:
        return jsonify({
            'success': False,
            'message': '缺少用户ID'
        })

    conn = get_db_connection()
    try:
        if new_password:
            conn.execute(
                "UPDATE users SET nickname = ?, password = ? WHERE id = ?",
                (nickname, new_password, user_id)
            )
        else:
            conn.execute(
                "UPDATE users SET nickname = ? WHERE id = ?",
                (nickname, user_id)
            )
        conn.commit()

        return jsonify({
            'success': True
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })
    finally:
        conn.close()


# 删除用户
@app.route('/admin/delete_user', methods=['POST'])
def admin_delete_user():
    if not is_admin():
        return jsonify({
            'success': False,
            'message': '需要管理员权限'
        })

    user_id = request.form.get('user_id')

    if not user_id:
        return jsonify({
            'success': False,
            'message': '缺少用户ID'
        })

    conn = get_db_connection()
    try:
        # 检查是否是管理员
        user = conn.execute(
            "SELECT username FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if user['username'] == 'admin':
            return jsonify({
                'success': False,
                'message': '不能删除管理员账号'
            })

        # 删除用户相关数据
        conn.execute("DELETE FROM user_preferences WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()

        return jsonify({
            'success': True
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })
    finally:
        conn.close()


@app.route('/movie/<int:movie_id>')
def movie_detail(movie_id):
    conn = get_db_connection()
    try:
        movie = conn.execute(
            'SELECT * FROM movies WHERE id = ?',
            (movie_id,)
        ).fetchone()

        if movie is None:
            abort(404)

        # 获取登录状态和用户名
        user_id = session.get('user_id')
        username = None
        if user_id:
            user = conn.execute(
                "SELECT username FROM users WHERE id = ?",
                (user_id,)
            ).fetchone()
            if user:
                username = user['username']

        return render_template(
            'movie_detail.html',
            movie=movie,
            username=username,
            is_logged_in=bool(user_id)
        )
    finally:
        conn.close()


@app.route('/recommend_movie', methods=['POST'])
def recommend_movie():
    if 'user_id' not in session:
        return jsonify({
            'success': False,
            'message': '请先登录'
        })

    movie_id = request.form.get('movie_id')
    if not movie_id:
        return jsonify({
            'success': False,
            'message': '参数错误'
        })

    # TODO: 添加到用户推荐列表
    return jsonify({
        'success': True
    })


# 添加数字格式化过滤器
@app.template_filter('format_number')
def format_number(n):
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    return str(n)


# 注册用户专用的保存偏好设置接口
@app.route('/save_preferences_register', methods=['POST'])
def save_preferences_register():
    new_user = request.form.get('new_user_id', type=int)

    if not new_user:
        flash('参数错误', 'error')
        return redirect(url_for('register'))

    favorite_genre = request.form.get('favorite_genre')
    favorite_actor = request.form.get('favorite_actor')
    favorite_director = request.form.get('favorite_director')
    min_rating = request.form.get('min_rating', 0)
    min_year = request.form.get('min_year')
    max_year = request.form.get('max_year')

    try:
        min_year = int(min_year) if min_year else None
        max_year = int(max_year) if max_year else None
    except ValueError:
        flash('年份格式不正确', 'error')
        return redirect(url_for('preferences'))

    conn = get_db_connection()
    try:
        conn.execute('''INSERT OR REPLACE INTO user_preferences 
                        (user_id, favorite_genre, favorite_actor, favorite_director, min_rating, min_year, max_year)
                        VALUES (?, ?, ?, ?, ?, ?, ?)''',
                     (new_user, favorite_genre, favorite_actor, favorite_director, min_rating, min_year, max_year))
        conn.commit()

        flash('偏好设置已保存，请登录', 'success')
        return redirect(url_for('login'))

    except Exception as e:
        flash(f'保存失败：{str(e)}', 'error')
        return redirect(url_for('preferences'))
    finally:
        conn.close()


if __name__ == '__main__':

    app.run(debug=True)
