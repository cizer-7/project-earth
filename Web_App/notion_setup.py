import os
from notion_client import Client
import json

notion_token = os.environ.get("NOTION_TOKEN")
client = Client(auth=notion_token)

parent_page_id = "de817d74545044dca3af14a6623f8e1a"

database_schema = {
    "title": [
        {
            "type": "text",
            "text": {"content": "Project Earth Intelligence Database"}
        }
    ],
    "parent": {
        "type": "page_id",
        "page_id": parent_page_id
    },
    "properties": {
        "Title": {"title": {}},
        "Speaker": {"select": {}},
        "Channel": {"select": {}},
        "YouTube URL": {"url": {}},
        "Date": {"date": {}},
        "Status": {"select": {"options": [
            {"name": "done", "color": "green"},
            {"name": "error", "color": "red"}
        ]}},
        "Tags": {"multi_select": {}},
        "Executive Summary": {"rich_text": {}}
    }
}

try:
    print(f"Creating database under page {parent_page_id}...")
    new_db = client.databases.create(**database_schema)
    print(f"✅ Database created successfully!")
    print(f"DATABASE_ID: {new_db['id']}")
    print(f"URL: {new_db['url']}")
    
    # Save the ID to a config file for finalize_note.py to use
    config_path = os.path.join(os.environ.get("PROJECT_EARTH_DIR", os.path.join(os.path.dirname(__file__), "..")), "Web_App", "notion_config.json")
    with open(config_path, "w") as f:
        json.dump({"DATABASE_ID": new_db['id']}, f)
    print(f"Config saved to {config_path}")

except Exception as e:
    print(f"❌ Error creating database: {e}")
