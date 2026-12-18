import requests

def send_whatsapp_alert(to_number, message):
    """
    Sends a real push notification via ntfy.sh (Free service).
    The user can subscribe to the topic 'ai_job_agent_{to_number.strip("+")}'
    on the ntfy app or website.
    """
    topic = f"ai_job_agent_{to_number.strip('+')}" if to_number else "ai_job_agent_updates"
    try:
        requests.post(f"https://ntfy.sh/{topic}",
                      data=message.encode('utf-8'),
                      headers={
                          "Title": "🤖 AI Job Agent Alert",
                          "Priority": "high",
                          "Tags": "robot,briefcase"
                      })
        return True
    except Exception as e:
        print(f"Alert failed: {e}")
        return False

def trigger_high_match_alert(user_data, job_data):
    msg = f"Hey {user_data['name']}! 🤖 I found a 90%+ match for you: {job_data['title']} at {job_data['company']}. Check your dashboard to apply!"
    phone = user_data.get('phone', 'general')
    return send_whatsapp_alert(phone, msg)
