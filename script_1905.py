import requests
from bs4 import BeautifulSoup
import pandas as pd
import time

# 定义请求头，模拟浏览器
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


def get_carousel_data(url):
    """
    访问1905网站首页，爬取轮播图区域数据。
    提取每个轮播图项的链接、图片链接和描述信息。
    """
    resp = requests.get(url, headers=HEADERS)
    if resp.status_code != 200:
        print(f"请求失败，状态码：{resp.status_code}")
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    # 定位轮播图容器，使用 id="carousel_main"
    carousel_div = soup.find("div", id="carousel_main")
    if not carousel_div:
        print("未找到轮播图容器")
        return []

    data_list = []
    # 找到轮播图项所在的 <ul> 列表
    ul_tag = carousel_div.find("ul")
    if not ul_tag:
        print("未找到轮播图项的 <ul> 容器")
        return []

    li_tags = ul_tag.find_all("li")
    for li in li_tags:
        a_tag = li.find("a")
        if not a_tag:
            continue
        link = a_tag.get("href", "").strip()
        # 如果链接以 '//' 开头，则补充 https:
        link = get_full_url(link)
        # 也可以获取 a 标签的 title 属性作为描述信息
        title = a_tag.get("title", "").strip()

        img_tag = a_tag.find("img")
        if not img_tag:
            continue
        img_src = img_tag.get("src", "").strip()
        img_src = get_full_url(img_src)
        alt = img_tag.get("alt", "").strip()

        data_list.append({
            "链接": link,
            "图片链接": img_src,
            "描述": title if title else alt
        })

    return data_list


def main():
    url = "https://vip.1905.com/"
    print(f"正在访问：{url}")
    carousel_data = get_carousel_data(url)
    if not carousel_data:
        print("未爬取到任何轮播图数据")
        return

    # 可选：设置短暂延时
    time.sleep(1)

    # 构建 DataFrame 并保存为 Excel 文件
    df = pd.DataFrame(carousel_data)
    output_file = "1905_carousel.xlsx"
    df.to_excel(output_file, index=False)
    print(f"轮播图数据已保存至 {output_file}")


if __name__ == "__main__":
    main()
