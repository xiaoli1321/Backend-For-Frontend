import zendesk
import sys

ticket_id = sys.argv[1]
print(f"Fetching attachments for ticket {ticket_id}")
atts = zendesk.get_latest_comment_attachments(ticket_id)
print(atts)
