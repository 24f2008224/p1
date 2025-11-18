import os
import time
import requests
import base64
from flask import Flask, request, jsonify
from dotenv import load_dotenv
from github import Github

load_dotenv()

app = Flask(__name__)

SECRET = os.getenv("SECRET")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

def llm_generate_app(brief, attachments=None):
    """
    Simulates an LLM call to generate application files.
    """
    prompt = f"Generate a web application based on the following brief:\n\n{brief}\n\n"
    if attachments:
        prompt += "The following attachments are provided:\n"
        for attachment in attachments:
            prompt += f"- {attachment['name']}\n"

    html_content = f"""<!DOCTYPE html>
<html>
<head>
    <title>Generated App</title>
</head>
<body>
    <h1>Generated App</h1>
    <p>Brief: {brief}</p>
</body>
</html>"""
    js_content = "// Placeholder for generated JavaScript\nconsole.log('Hello from the generated app!');"
    css_content = "/* Placeholder for generated CSS */\nbody { font-family: sans-serif; }"
    readme_content = f"# Generated App\n\nThis app was generated based on the following brief:\n\n> {brief}"
    if attachments:
        readme_content += "\n\n## Attachments\n\n"
        for attachment in attachments:
            readme_content += f"- {attachment['name']}\n"

    files = {
        "index.html": html_content,
        "script.js": js_content,
        "style.css": css_content,
        "README.md": readme_content
    }
    
    if attachments:
        for attachment in attachments:
            if 'base64,' in attachment['url']:
                _header, encoded = attachment['url'].split('base64,', 1)
                data = base64.b64decode(encoded)
                try:
                    # If it's text, decode it
                    files[attachment['name']] = data.decode('utf-8')
                except UnicodeDecodeError:
                    # Otherwise, keep it as bytes
                    files[attachment['name']] = data
    return files


def create_or_update_repo(task_name, app_files, round_num):
    g = Github(GITHUB_TOKEN)
    user = g.get_user()
    repo_name = f"app-gen-{task_name}"

    if round_num == 1:
        try:
            repo = user.create_repo(repo_name, private=False)
        except Exception as e:
            if "name already exists" in str(e):
                repo = user.get_repo(repo_name)
            else:
                raise e
    else:
        repo = user.get_repo(repo_name)

    # Use requests to create/update all files, as it handles binary data correctly
    for path, content in app_files.items():
        sha = None
        try:
            existing_file = repo.get_contents(path, ref="main")
            sha = existing_file.sha
        except Exception:
            pass  # File doesn't exist

        if isinstance(content, bytes):
            content_b64 = base64.b64encode(content).decode('utf-8')
        else:
            content_b64 = base64.b64encode(content.encode('utf-8')).decode('utf-8')

        url = f"https://api.github.com/repos/{user.login}/{repo.name}/contents/{path}"
        headers = {
            "Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json",
        }
        message = f"Update for round {round_num}: {path}" if sha else f"Commit for round {round_num}: {path}"
        payload = {"message": message, "content": content_b64, "branch": "main"}
        if sha:
            payload["sha"] = sha
        
        response = requests.put(url, headers=headers, json=payload)
        if response.status_code not in [200, 201]:
            raise Exception(f"Failed to commit {path}: {response.text}")

    # Create MIT License in round 1 if it doesn't exist
    if round_num == 1:
        try:
            repo.get_contents("LICENSE", ref="main")
        except Exception: # Not found, create it
            content_b64 = base64.b64encode(mit_license_text.encode('utf-8')).decode('utf-8')
            url = f"https://api.github.com/repos/{user.login}/{repo.name}/contents/LICENSE"
            headers = { "Authorization": f"token {GITHUB_TOKEN}", "Accept": "application/vnd.github.v3+json" }
            payload = {"message": "Add MIT License", "content": content_b64, "branch": "main"}
            response = requests.put(url, headers=headers, json=payload)
            if response.status_code not in [200, 201]:
                raise Exception(f"Failed to commit LICENSE: {response.text}")
    
    # Enable GitHub Pages in round 1
    pages_url = f"https://{user.login}.github.io/{repo.name}/"
    if round_num == 1:
        headers = {
            "Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json"
        }
        pages_payload = {"source": {"branch": "main", "path": "/"}}
        pages_endpoint = f"https://api.github.com/repos/{user.login}/{repo.name}/pages"
        response = requests.post(pages_endpoint, headers=headers, json=pages_payload)
        if response.status_code not in [201, 409]:
            raise Exception(f"Failed to enable GitHub Pages: {response.text}")
        
        # Poll for deployment
        for _ in range(30): # Poll for up to 30 seconds
            try:
                response = requests.get(pages_url)
                if response.status_code == 200:
                    break
            except requests.ConnectionError:
                pass
            time.sleep(1)

    latest_commit = repo.get_branch("main").commit
    return repo.html_url, latest_commit.sha, pages_url
    
def notify_evaluation(evaluation_url, payload):
    delay = 1
    for i in range(4): # Try up to 4 times
        try:
            response = requests.post(evaluation_url, json=payload, headers={'Content-Type': 'application/json'})
            if response.status_code == 200:
                print("Successfully notified evaluation URL.")
                return True
            else:
                print(f"Failed to notify evaluation URL. Status code: {response.status_code}, Response: {response.text}")
        except requests.exceptions.RequestException as e:
            print(f"An error occurred while notifying the evaluation URL: {e}")
        
        time.sleep(delay)
        delay *= 2
    return False

@app.route('/api-endpoint', methods=['POST'])
def handle_request():
    data = request.get_json()
    required_fields = ['secret', 'email', 'task', 'round', 'nonce', 'brief', 'evaluation_url']
    if not data or not all(field in data for field in required_fields):
        return jsonify({"error": "Missing required fields"}), 400

    if data['secret'] != SECRET:
        return jsonify({"error": "Invalid secret"}), 401

    attachments = data.get('attachments')
    app_files = llm_generate_app(data['brief'], attachments)
    
    repo_url, commit_sha, pages_url = create_or_update_repo(data['task'], app_files, data['round'])
    
    evaluation_payload = {
        "email": data['email'],
        "task": data['task'],
        "round": data['round'],
        "nonce": data['nonce'],
        "repo_url": repo_url,
        "commit_sha": commit_sha,
        "pages_url": pages_url,
    }
    
    notify_evaluation(data['evaluation_url'], evaluation_payload)
    return jsonify({"status": "success", "repo_url": repo_url})

mit_license_text = """MIT License

Copyright (c) 2023

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT of OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

if __name__ == '__main__':
    app.run(debug=True, port=os.getenv("PORT", 8080))
