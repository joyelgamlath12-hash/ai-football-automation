
import os
import requests
import xml.etree.ElementTree as ET
from datetime import datetime

RSS_FEEDS = {
    "BBC Football": "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "ESPN Football": "https://www.espn.com/espn/rss/soccer/news"
}

def get_football_news():
    news = []

    for source, url in RSS_FEEDS.items():
        try:
            response = requests.get(url, timeout=20)
            response.raise_for_status()

            root = ET.fromstring(response.content)

            for item in root.findall(".//item")[:10]:
                title = item.findtext("title", default="No title")
                link = item.findtext("link", default="")
                description = item.findtext("description", default="")

                news.append({
                    "source": source,
                    "title": title,
                    "link": link,
                    "description": description
                })

        except Exception as error:
            print(f"{source} error: {error}")

    return news


def main():
    print("AI FOOTBALL AUTOMATION STARTED")

    news = get_football_news()

    os.makedirs("output", exist_ok=True)

    filename = datetime.now().strftime(
        "output/football_%Y-%m-%d_%H-%M.md"
    )

    with open(filename, "w", encoding="utf-8") as file:
        file.write("# AI Football News Report\n\n")

        file.write(
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n"
        )

        for index, item in enumerate(news, 1):
            file.write(f"## {index}. {item['title']}\n\n")
            file.write(f"Source: {item['source']}\n\n")
            file.write(f"{item['description']}\n\n")
            file.write(f"Link: {item['link']}\n\n")
            file.write("---\n\n")

    print(f"Collected {len(news)} news items.")
    print(f"Report saved: {filename}")


if __name__ == "__main__":
    main()
