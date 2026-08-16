import requests

base = 'http://127.0.0.1:8000'

r = requests.post(f'{base}/children', json={'name': 'Test Kid', 'age': 8})
print('create child', r.status_code, r.text)
child_id = r.json().get('id')

r2 = requests.get(f'{base}/quiz/next/{child_id}')
print('next question', r2.status_code, r2.text)

r3 = requests.get(f'{base}/lessons')
print('lessons', r3.status_code, r3.text)
