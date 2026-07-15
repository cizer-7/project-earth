import sys
from radar import sync_claims_from_notes
from timeline_manager import sync_timeline_from_notes

print("🛰️ Syncing claims from notes...")
claims_count = sync_claims_from_notes()
print(f"✅ Extracted {claims_count} claims.")

print("\n⏳ Syncing timeline events from notes...")
events_count = sync_timeline_from_notes()
print(f"✅ Extracted {events_count} events.")

print("\n🚀 Sync complete!")
