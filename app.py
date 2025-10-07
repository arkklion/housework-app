# app.py の全文 (ユーザー管理機能を追加)

from flask import Flask, render_template, g, redirect, url_for, request, session, jsonify
import sqlite3
from datetime import datetime, timedelta, date

app = Flask(__name__)
# セッションの設定
app.secret_key = 'your_super_secret_key_for_session' 

# データベースファイルのパス
DATABASE = 'Houseworkapp.db' 

# 管理者ユーザーの設定 (パスワードは '1234' に変更済みと仮定)
ADMIN_ID = 99
ADMIN_USERNAME = "Manager"
ADMIN_PASSWORD = "1234" 

# ----------------------------------------------------
# データベース接続に関する共通のコード
# ----------------------------------------------------

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

# ----------------------------------------------------
# メッセージ未読件数を取得するヘルパー関数
# ----------------------------------------------------
def get_unread_message_count(user_id):
    """メッセージ件数を取得し、投稿者ではない場合にカウントを増やす（簡易実装）"""
    db = get_db()
    
    # すべてのメッセージを取得（古いものから順に）
    cursor = db.cursor()
    cursor.execute("""
        SELECT T1.user_id, T2.name AS user_name, T1.content
        FROM "MESSAGES" T1
        JOIN "USERS" T2 ON T1.user_id = T2.id
        ORDER BY T1.timestamp DESC
    """)
    all_messages = cursor.fetchall()
    
    # 自分が投稿したメッセージの数を数える
    my_posts_count = sum(1 for msg in all_messages if msg['user_id'] == user_id)
    
    # 暫定的な未読件数: 総メッセージ数 - 自分の投稿数
    unread_count = len(all_messages) - my_posts_count
    
    # 未読件数は 0 以上とする
    return max(0, unread_count)
# ----------------------------------------------------


# ----------------------------------------------------
# ログイン・ログアウト処理 
# ----------------------------------------------------

@app.route('/login', methods=['GET', 'POST'])
def login():
    db = get_db()
    cursor = db.cursor()
    # 管理者ユーザーを除外して表示
    cursor.execute('SELECT id, name FROM "USERS" WHERE id != ? ORDER BY id', (ADMIN_ID,))
    users = [dict(row) for row in cursor.fetchall()]

    if request.method == 'POST':
        user_id = request.form.get('user_id')
        if user_id:
            session['user_id'] = int(user_id)
            return redirect(url_for('mypage')) 
    
    return render_template('login.html', users=users)

@app.route('/admin_login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        # 簡易的なパスワードチェック
        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session['user_id'] = ADMIN_ID
            return redirect(url_for('mypage'))
        else:
            return render_template('admin_login.html', error="ユーザー名またはパスワードが違います。", ADMIN_USERNAME=ADMIN_USERNAME)

    return render_template('admin_login.html', ADMIN_USERNAME=ADMIN_USERNAME)


@app.route('/logout')
def logout():
    session.pop('user_id', None)
    return redirect(url_for('index'))

# ----------------------------------------------------
# ホーム画面の処理
# ----------------------------------------------------

@app.route('/')
def index():
    db = get_db()
    cursor = db.cursor()
    
    # ユーザーとタスクを取得（フォーム用）
    # 管理者ユーザーを除外して表示
    cursor.execute('SELECT id, name FROM "USERS" WHERE id != ? ORDER BY id', (ADMIN_ID,))
    users = [dict(row) for row in cursor.fetchall()]
    cursor.execute('SELECT id, title FROM "TASKS" ORDER BY id')
    tasks = [dict(row) for row in cursor.fetchall()]
    
    # ... (タスク記録の取得ロジックは変更なし) ...
    cursor.execute("""
        SELECT 
            T1.id, T2.name AS user_name, T3.title AS task_title, T1.date, T1.is_done
        FROM "USER_TASK_RECORDS" T1 
        JOIN "USERS" T2 ON T1.user_id = T2.id
        JOIN "TASKS" T3 ON T1.task_id = T3.id
        WHERE T1.is_deleted = 0
        ORDER BY 
            T1.is_done ASC, T1.date ASC        
    """)
    all_task_records = [dict(row) for row in cursor.fetchall()]

    # 2. 今月のタスクのみを抽出する処理 (省略)
    today = date.today()
    first_day_of_month = today.replace(day=1)
    
    if today.month == 12:
        last_day_of_month = today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
    else:
        last_day_of_month = today.replace(month=today.month + 1, day=1) - timedelta(days=1)
    
    current_month_task_records = [] 
    near_deadline_tasks = []
    
    for task in all_task_records: 
        try:
            task_date = datetime.strptime(task['date'], '%Y-%m-%d').date()
        except ValueError:
            continue
            
        if first_day_of_month <= task_date <= last_day_of_month:
            current_month_task_records.append(task)
            
        one_week_later = today + timedelta(days=7) 
        if task['is_done'] == 0:
            if today <= task_date <= one_week_later:
                near_deadline_tasks.append(task)
            
    # メッセージ未読件数とユーザーIDを渡す
    user_id = session.get('user_id')
    unread_count = get_unread_message_count(user_id) if user_id and user_id != ADMIN_ID else 0
    
    return render_template('index.html', 
                           task_records=current_month_task_records, 
                           near_deadline_tasks=near_deadline_tasks,
                           users=users,
                           tasks=tasks,
                           unread_count=unread_count, 
                           current_user_id=user_id,
                           is_admin=user_id == ADMIN_ID) # 管理者フラグを渡す


# ----------------------------------------------------
# タスク追加/削除処理
# ----------------------------------------------------
@app.route('/add_task_record', methods=['POST'])
def add_task_record():
    user_id = request.form.get('user_id')
    task_id_str = request.form.get('task_id')
    new_task_title = request.form.get('new_task_title') 
    date_str = request.form.get('date')
    db = get_db()
    
    task_id = None
    
    # 新しいタスクが入力された場合の処理
    if new_task_title and new_task_title.strip() != "":
        # 新しいタスクをTASKSテーブルに挿入
        cursor = db.execute("INSERT INTO \"TASKS\" (title) VALUES (?)", (new_task_title.strip(),))
        task_id = cursor.lastrowid # 新しく挿入されたタスクのIDを取得
        db.commit()
    elif task_id_str and task_id_str != "":
        # 既存のタスクが選択された場合
        task_id = int(task_id_str)
        
    if task_id and user_id:
        db.execute("""
            INSERT INTO "USER_TASK_RECORDS" (user_id, task_id, date, is_done, is_deleted) 
            VALUES (?, ?, ?, 0, 0)
            """, (user_id, task_id, date_str))
        db.commit()
    
    return redirect(url_for('index'))


@app.route('/toggle_done/<int:record_id>/<int:current_is_done>')
def toggle_done(record_id, current_is_done):
    db = get_db()
    new_is_done = 1 - current_is_done 
    db.execute("UPDATE \"USER_TASK_RECORDS\" SET is_done = ? WHERE id = ?", (new_is_done, record_id))
    db.commit() 
    return redirect(url_for('index'))


@app.route('/bulk_delete_task_records', methods=['POST'])
def bulk_delete_task_records():
    record_ids = request.form.getlist('record_ids')
    if record_ids:
        db = get_db()
        placeholders = ','.join(['?'] * len(record_ids))
        db.execute(f"""
            UPDATE "USER_TASK_RECORDS" SET is_deleted = 1 
            WHERE id IN ({placeholders})
            """, record_ids)
        db.commit()
    return redirect(url_for('index'))

@app.route('/complete_task/<int:task_id>', methods=['POST'])
def complete_task_api(task_id):
    db = get_db()
    try:
        db.execute("UPDATE \"USER_TASK_RECORDS\" SET is_done = 1 WHERE id = ?", (task_id,))
        db.commit()
        return jsonify({'success': True, 'message': 'タスクを完了にしました'}), 200
    except Exception as e:
        print(f"Error completing task {task_id}: {e}")
        return jsonify({'success': False, 'message': 'データベースエラーにより完了できませんでした'}), 500

@app.route('/uncomplete_task/<int:task_id>', methods=['POST'])
def uncomplete_task_api(task_id):
    db = get_db()
    try:
        db.execute("UPDATE \"USER_TASK_RECORDS\" SET is_done = 0 WHERE id = ?", (task_id,))
        db.commit()
        return jsonify({'success': True, 'message': 'タスクを未完了に戻しました'}), 200
    except Exception as e:
        print(f"Error uncompleting task {task_id}: {e}")
        return jsonify({'success': False, 'message': 'データベースエラーにより未完了に戻せませんでした'}), 500
# ----------------------------------------------------


## ----------------------------------------------------
# マイページの処理
# ----------------------------------------------------
# app.py の TASK_EMOJIS 辞書をこの内容に修正してください

TASK_EMOJIS = {
    '洗濯': '👕', 
    'ゴミ捨て': '🗑️', 
    '料理': '🍳', 
    '犬の散歩': '🐕', 
    '買い出し': '🛒', # ★カンマ追加
    'リビング掃除': '🧹', # ★カンマ追加
    '風呂掃除': '🛁',
    'トイレ掃除': '🚽',
    'キッチン掃除': '🚰', 
    '外掃除': '🪴',
}
DEFAULT_EMOJI = '💡' # リストにないタスク用のデフォルト絵文字

@app.route('/mypage')
def mypage():
    user_id = session.get('user_id')
    if user_id is None:
        return redirect(url_for('login'))
        
    db = get_db()
    cursor = db.cursor()
    today = date.today()
    
    # ログイン中のユーザー名を取得 
    if user_id == ADMIN_ID:
        current_user_name = ADMIN_USERNAME # 管理者名
        # ★★★ 修正 1-1: 管理者なら全ユーザーのタスクを取得する ★★★
        task_filter_clause = ""
        filter_params = ()
    else:
        cursor.execute('SELECT name FROM "USERS" WHERE id = ?', (user_id,))
        current_user = cursor.fetchone()
        current_user_name = current_user['name'] if current_user else "不明なユーザー"
        # ★★★ 修正 1-2: 一般ユーザーなら自分のタスクのみに限定 ★★★
        task_filter_clause = "AND T1.user_id = ?"
        filter_params = (user_id,)
    
    # 1. ログイン中のユーザー（または管理者なら全ユーザー）のタスク記録を取得 
    cursor.execute(f"""
        SELECT 
            T1.id, T2.name AS user_name, T3.title AS task_title, T1.date, T1.is_done
        FROM "USER_TASK_RECORDS" T1 JOIN "USERS" T2 ON T1.user_id = T2.id
        JOIN "TASKS" T3 ON T1.task_id = T3.id
        WHERE T1.is_deleted = 0 {task_filter_clause}
        ORDER BY T1.date ASC
    """, filter_params)
    all_task_records = [dict(row) for row in cursor.fetchall()]

    # ... (タスクのフィルタリングロジックは変更なし) ...
    three_days_later = today + timedelta(days=3)
    near_three_day_tasks = []
    overdue_tasks = []
    # 修正1により、このリストには管理者がログインしている場合、全ユーザーのタスクが入りますが、
    # マイページは個人ユースを想定しているため、ここではこのままとします。
    upcoming_incomplete_tasks = [] 

    for task in all_task_records:
        try:
            task_date = datetime.strptime(task['date'], '%Y-%m-%d').date()
        except ValueError:
            continue
        
        if task['is_done'] == 0:
            if task_date < today:
                overdue_tasks.append(task)
            # ★★★ 修正 1-3: 「3日以内」と「期限切れ」のタスクは全ユーザー分を表示 ★★★
            # マイページの上部表示は「個人」ではなく「アプリ全体」のステータスと解釈し、全タスクを含めます。
            if task_date < today:
                overdue_tasks.append(task)
            else:
                upcoming_incomplete_tasks.append(task)
                if task_date <= three_days_later:
                    near_three_day_tasks.append(task)
            
    # 3. カレンダーデータ整形 
    calendar_data = {}
    task_details_by_date = {} 

    for task in all_task_records:
        task_date_str = task['date']
        task_title = task['task_title']
        
        # 絵文字を取得。存在しない場合は「💡」を使用
        emoji = TASK_EMOJIS.get(task_title, DEFAULT_EMOJI)
        
        if task_date_str not in calendar_data:
            calendar_data[task_date_str] = '' # 文字列として初期化
            task_details_by_date[task_date_str] = []

        # カレンダー上のアイコンは、ユーザーに関係なく表示
        if task['is_done'] == 0:
            # 未完了の場合は絵文字をそのまま追加
            calendar_data[task_date_str] += emoji
        else:
            # 完了の場合は取り消し線を付けて追加
            calendar_data[task_date_str] += f'<s>{emoji}</s>'

        # ★★★ 修正 2-1: モーダル用のデータにユーザー名を追加 ★★★
        task_details_by_date[task_date_str].append({
            'id': task['id'],
            'title': task_title,
            'user_name': task['user_name'], # ユーザー名を追加！
            'is_done': task['is_done'],
            'emoji': emoji # モーダル表示用に絵文字を渡す
        })
    
    # 4. カレンダーの月表示に必要な日付のリストを作成 ... (変更なし) ...
    first_day_of_month = today.replace(day=1)
    if today.month == 12:
        last_day_of_month = today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
    else:
        last_day_of_month = today.replace(month=today.month + 1, day=1) - timedelta(days=1)
    
    start_date = first_day_of_month - timedelta(days=first_day_of_month.weekday())
    end_date = last_day_of_month + timedelta(days=(6 - last_day_of_month.weekday()))
    
    current_date = start_date
    date_range = []
    while current_date <= end_date:
        date_range.append(current_date)
        current_date += timedelta(days=1)
        
    # メッセージ未読件数を渡す
    unread_count = get_unread_message_count(user_id) if user_id and user_id != ADMIN_ID else 0
    
    return render_template('mypage.html', 
                           current_user_name=current_user_name,
                           near_three_day_tasks=near_three_day_tasks,
                           overdue_tasks=overdue_tasks, 
                           calendar_data=calendar_data,
                           date_range=date_range,
                           today=today,
                           task_details_json=task_details_by_date,
                           unread_count=unread_count, 
                           current_user_id=user_id,
                           is_admin=user_id == ADMIN_ID) # 管理者フラグを渡す


# ----------------------------------------------------
# 管理者用機能（タスク管理）
# ----------------------------------------------------

@app.route('/delete_task/<int:task_id>', methods=['POST'])
def delete_task(task_id):
    user_id = session.get('user_id')
    
    # 管理者(ID 99)以外はアクセスを拒否する
    if user_id != ADMIN_ID:
        return "管理者権限が必要です。", 403 

    db = get_db()
    
    # 1. 削除対象のタスク名を取得（確認のため）
    cursor = db.execute("SELECT title FROM \"TASKS\" WHERE id = ?", (task_id,))
    task_title = cursor.fetchone()
    
    if not task_title:
        return f"タスクID {task_id} は見つかりませんでした。", 404

    # 2. 関連するUSER_TASK_RECORDSのレコードを物理的に削除する
    db.execute("DELETE FROM \"USER_TASK_RECORDS\" WHERE task_id = ?", (task_id,))
    
    # 3. TASKSテーブルからタスクを削除する
    db.execute("DELETE FROM \"TASKS\" WHERE id = ?", (task_id,))
    db.commit()
    
    return redirect(url_for('admin_tasks')) # ★リダイレクト先をadmin_tasksに修正

@app.route('/@admin/tasks', methods=['GET']) # POST処理を admin_update_tasks に移譲
def admin_tasks():
    user_id = session.get('user_id')
    
    # 管理者以外はアクセス拒否
    if user_id != ADMIN_ID:
        return redirect(url_for('index'))

    db = get_db()
    cursor = db.cursor()
    
    # 既存の全タスクを取得
    cursor.execute('SELECT id, title FROM "TASKS" ORDER BY id')
    db_tasks = [dict(row) for row in cursor.fetchall()]

    # 現在のTASK_EMOJIS辞書と統合してテンプレートに渡すデータを作成
    # 辞書にないタスクにはDEFAULT_EMOJIを割り当てておく
    tasks_with_emojis = []
    for task in db_tasks:
        current_emoji = TASK_EMOJIS.get(task['title'], DEFAULT_EMOJI)
        tasks_with_emojis.append({
            'id': task['id'],
            'title': task['title'],
            'emoji': current_emoji # 現在の絵文字
        })

    # GETリクエストの場合、管理画面のテンプレートをレンダリング
    return render_template('admin_tasks.html', tasks=tasks_with_emojis)


@app.route('/@admin/update_tasks', methods=['POST'])
def admin_update_tasks():
    user_id = session.get('user_id')
    
    # 管理者以外はアクセス拒否
    if user_id != ADMIN_ID:
        return "管理者権限が必要です。", 403

    db = get_db()
    
    # フォームから送信されたデータを処理
    new_task_title = request.form.get('new_task_title', '').strip() 

    # 既存のタスクを更新
    for key, value in request.form.items():
        if key.startswith('task_title_'):
            task_id = key.split('_')[-1]
            title = value.strip()
            
            if not title:
                continue
            
            db.execute('UPDATE "TASKS" SET title = ? WHERE id = ?', (title, task_id))

    # 新規タスクの追加
    if new_task_title:
        cursor = db.execute('SELECT id FROM "TASKS" WHERE title = ?', (new_task_title,))
        if cursor.fetchone() is None:
            db.execute('INSERT INTO "TASKS" (title) VALUES (?)', (new_task_title,))
        
    db.commit() 
    
    # 管理画面に戻る
    return redirect(url_for('admin_tasks'))


# ★★★ 新規追加: ユーザー管理画面のルート ★★★
@app.route('/@admin/users', methods=['GET'])
def admin_users():
    user_id = session.get('user_id')
    
    # 管理者以外はアクセス拒否
    if user_id != ADMIN_ID:
        return redirect(url_for('index'))

    db = get_db()
    cursor = db.cursor()
    
    # 管理者ユーザーを除いた全ユーザーを取得
    cursor.execute('SELECT id, name FROM "USERS" WHERE id != ? ORDER BY id', (ADMIN_ID,))
    users = [dict(row) for row in cursor.fetchall()]

    # テンプレートをレンダリング
    return render_template('admin_tasks.html', users=users, active_tab='users')


# ★★★ 新規追加: ユーザー情報更新のルート ★★★
@app.route('/@admin/update_users', methods=['POST'])
def admin_update_users():
    user_id = session.get('user_id')
    
    # 管理者以外はアクセス拒否
    if user_id != ADMIN_ID:
        return "管理者権限が必要です。", 403

    db = get_db()
    
    # フォームから送信されたデータ
    new_user_name = request.form.get('new_user_name', '').strip()

    # 既存のユーザー名を更新
    for key, value in request.form.items():
        # ユーザー名のデータのみを抽出 (例: 'user_name_1', 'user_name_2'...)
        if key.startswith('user_name_'):
            user_id_to_update = key.split('_')[-1]
            name = value.strip()
            
            # ユーザー名が空欄の場合はスキップ
            if not name:
                continue
            
            # データベースのユーザー名を更新
            db.execute('UPDATE "USERS" SET name = ? WHERE id = ?', (name, user_id_to_update))

    # 新規ユーザーの追加
    if new_user_name:
        # 既に存在するかチェック
        cursor = db.execute('SELECT id FROM "USERS" WHERE name = ?', (new_user_name,))
        if cursor.fetchone() is None:
            # 存在しない場合のみ追加。IDは自動採番されると仮定
            db.execute('INSERT INTO "USERS" (name) VALUES (?)', (new_user_name,))
        
    db.commit() # すべての変更をコミット
    
    # ユーザー管理画面に戻る
    return redirect(url_for('admin_users'))

# ----------------------------------------------------
# メッセージ画面の処理 (変更なし)
# ----------------------------------------------------
@app.route('/message', methods=['GET', 'POST'])
def message():
    user_id = session.get('user_id')
    if user_id is None:
        return redirect(url_for('login'))
        
    db = get_db()
    
    if request.method == 'POST':
        content = request.form.get('content')
        if content:
            # 投稿処理
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            db.execute(
                """
                INSERT INTO "MESSAGES" (user_id, content, timestamp)
                VALUES (?, ?, ?)
                """,
                (user_id, content, timestamp)
            )
            db.commit()
            return redirect(url_for('message'))

    # メッセージの取得
    cursor = db.cursor()
    cursor.execute("""
        SELECT 
            T1.id, 
            T2.name AS user_name, 
            T1.user_id, 
            T1.content, 
            T1.timestamp
        FROM "MESSAGES" T1
        JOIN "USERS" T2 ON T1.user_id = T2.id
        ORDER BY T1.timestamp ASC 
    """)
    messages = [dict(row) for row in cursor.fetchall()]

    # テンプレートへのレンダリング
    return render_template('message.html', 
                           messages=messages, 
                           current_user_id=user_id)

# ----------------------------------------------------
# 他の画面のダミーページ
# ----------------------------------------------------

@app.route('/settings')
def settings():
    return "<h1>設定画面 (このルートは使っていません)</h1>"

if __name__ == '__main__':
    app.run(debug=True)