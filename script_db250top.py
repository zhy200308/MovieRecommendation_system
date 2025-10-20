import requests
from bs4 import BeautifulSoup, NavigableString, Tag
import time
import random
import re
import pandas as pd

# 用于存放爬取的电影数据
movies_data = []

# 随机 User-Agent 列表（可根据需要扩充）
user_agents = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.1 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; WOW64; rv:90.0) Gecko/20100101 Firefox/90.0",
    # 其它 User-Agent 可以继续添加
]

# 如果有浏览器 Cookie，请将其复制到下面，否则可尝试不设置或手动补充
cookie_str = "你的Cookie信息"  # 例如：bid=xxxx; ll=xxxx; ...

# 使用 session 保持 Cookie
session = requests.Session()

base_url = "https://movie.douban.com/top250"

for start in range(0, 250, 25):
    url = f"{base_url}?start={start}"
    # 每次请求随机选择一个 User-Agent，并带上其他常用请求头
    headers = {
        "User-Agent": random.choice(user_agents),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Referer": "https://www.douban.com/",
        "Connection": "keep-alive",
        "Cookie": cookie_str,  # 注意这里需要提供有效的 Cookie 信息
    }
    print(f"正在获取：{url}")

    try:
        response = session.get(url, headers=headers, timeout=10)
    except Exception as e:
        print(f"请求 {url} 失败：{e}")
        continue

    if response.status_code != 200:
        print(f"获取 {url} 失败，状态码：{response.status_code}")
        # 如果遇到 403，可考虑调大等待时间或检查 Cookie 是否有效
        time.sleep(random.uniform(5, 8))
        continue

    soup = BeautifulSoup(response.text, "html.parser")
    items = soup.find_all("div", class_="item")

    for item in items:
        # 图片链接
        pic_div = item.find("div", class_="pic")
        img_tag = pic_div.find("img") if pic_div else None
        image_url = img_tag["src"] if img_tag and img_tag.has_attr("src") else None

        # 标题：中文名与外文名
        hd = item.find("div", class_="hd")
        title_tags = hd.find_all("span", class_="title") if hd else []
        title = title_tags[0].get_text(strip=True) if title_tags else "未知影片中文名"
        foreign_title = ""
        if len(title_tags) > 1:
            foreign_title = title_tags[1].get_text(strip=True).replace("/", "").strip()
        else:
            other_span = hd.find("span", class_="other") if hd else None
            if other_span:
                foreign_title = other_span.get_text(strip=True).replace("/", "").strip()

        # 评分
        rating_tag = item.find("span", class_="rating_num")
        try:
            rating = float(rating_tag.get_text(strip=True)) if rating_tag else 0
        except Exception:
            rating = 0

        # 评价数
        star_div = item.find("div", class_="star")
        review_count = 0
        if star_div:
            span_tags = star_div.find_all("span")
            if span_tags:
                review_text = span_tags[-1].get_text(strip=True)
                m = re.search(r"(\d+)", review_text)
                if m:
                    review_count = int(m.group(1))

        # 概况（短评）
        inq_tag = item.find("span", class_="inq")
        description = inq_tag.get_text(strip=True) if inq_tag else "暂无描述"

        # 相关信息与详细数据解析
        bd = item.find("div", class_="bd")
        p_tag = bd.find("p") if bd else None
        info = p_tag.get_text(" ", strip=True) if p_tag else "暂无相关信息"

        # 初始化默认值
        director = "未知导演"
        actor = "未知演员"
        year = None
        country = "未知国家"
        leixing = "未知类型"

        if p_tag:
            contents = [c for c in p_tag.contents if isinstance(c, (NavigableString, Tag)) and str(c).strip()]
            if len(contents) >= 1:
                line1 = contents[0].strip() if isinstance(contents[0], str) else contents[0].get_text(" ", strip=True)
                m_director = re.search(r'导演:\s*([^/]+)', line1)
                if m_director:
                    director = m_director.group(1).strip()
                m_actor = re.search(r'主演:\s*(.*)', line1)
                if m_actor:
                    actor = m_actor.group(1).strip()
            if len(contents) >= 3:
                line2 = contents[2].strip() if isinstance(contents[2], str) else contents[2].get_text(" ", strip=True)
            else:
                lines = p_tag.get_text("\n").split("\n")
                line2 = lines[1].strip() if len(lines) > 1 else ""

            if line2:
                parts = [part.strip() for part in line2.split("/") if part.strip()]
                if len(parts) >= 1:
                    try:
                        year = int(parts[0])
                    except Exception:
                        year = None
                if len(parts) >= 2:
                    country = parts[1]
                if len(parts) >= 3:
                    leixing = " ".join(parts[2:])

        movies_data.append((
            title,  # 影片中文名
            foreign_title,  # 影片外国名
            leixing,  # 类型
            year,  # 年份
            director,  # 导演
            rating,  # 评分
            country,  # 国家
            actor,  # 主演
            review_count,  # 评价数
            description,  # 概况
            info,  # 相关信息
            image_url  # 图片链接
        ))

    # 随机等待 5～8 秒，降低请求频率
    time.sleep(random.uniform(5, 8))

# 将数据转换为 DataFrame 并保存为 Excel 文件
columns = ["影片中文名", "影片外国名", "类型", "年份", "导演", "评分", "国家", "主演", "评价数", "概况", "相关信息",
           "图片链接"]
df = pd.DataFrame(movies_data, columns=columns)
output_file = "douban_top250.xlsx"
df.to_excel(output_file, index=False, engine='openpyxl')
print(f"数据已保存至 {output_file}")
