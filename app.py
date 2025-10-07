from flask import Flask, render_template, g, redirect, url_for, request, session, jsonify
import sqlite3
from datetime import datetime, timedelta, date
import click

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


# ★★★ 修正 1: データベース初期化とカラム追加のコード (エラーハンドリング強化) ★★★
def init_db():
    """データベースのテーブルと、USERSテーブルにlast_message_viewカラムを初期化/追加する"""
    db = get_db()
    
    # ユーザーテーブル (USERS) - CREATE TABLE
    # ここでは既存のテーブル構造の定義を再掲
    db.execute("""
        CREATE TABLE IF NOT EXISTS "USERS" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );
    """)

    # ★★★ USERSテーブルに新しいカラムを追加 (ALTER TABLE) ★★★
    try:
        # 最後にメッセージを見た日時を記録するカラムを追加
        db.execute("""
            ALTER TABLE "USERS" 
            ADD COLUMN last_message_view TEXT DEFAULT '2000-01-01 00:00:00'; 
        """)
        db.commit()
    except sqlite3.OperationalError as e:
        # エラーメッセージに 'duplicate column name' が含まれている場合のみ無視する
        if "duplicate column name" in str(e):
            pass  # エラーを無視して続行
        else:
            raise # それ以外の致命的なエラーは報告する
    
    # タスク定義テーブル (TASKS)
    db.execute("""
        CREATE TABLE IF NOT EXISTS "TASKS" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL UNIQUE
        );
    """)
    
    # ユーザーのタスク実行記録テーブル (USER_TASK_RECORDS)
    db.execute("""
        CREATE TABLE IF NOT EXISTS "USER_TASK_RECORDS" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            task_id INTEGER NOT NULL,
            date TEXT NOT NULL,
            is_done INTEGER DEFAULT 0,
            is_deleted INTEGER DEFAULT 0,
            FOREIGN KEY (user_id) REFERENCES USERS(id),
            FOREIGN KEY (task_id) REFERENCES TASKS(id)
        );
    """)
    
    # メッセージテーブル (MESSAGES)
    db.execute("""
        CREATE TABLE IF NOT EXISTS "MESSAGES" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES USERS(id)
        );
    """)
    
    # 管理者ユーザーの存在を保証 (ID: 99)
    cursor = db.execute("SELECT id FROM USERS WHERE id = ?", (ADMIN_ID,))
    if cursor.fetchone() is None:
        # ★★★ INSERT時に新しいカラムにも初期値を入れる ★★★
        db.execute("INSERT INTO USERS (id, name, last_message_view) VALUES (?, ?, '2000-01-01 00:00:00')", (ADMIN_ID, ADMIN_USERNAME)) 
    else:
        # 既存の全ユーザーのlast_message_viewがNULLだった場合に初期値を設定
        db.execute("UPDATE USERS SET last_message_view = '2000-01-01 00:00:00' WHERE last_message_view IS NULL")

    db.commit()


@app.cli.command('initdb')
def init_db_command():
    """ターミナルからデータベースの初期化を実行するためのコマンド"""
    init_db()
    click.echo('Initialized the database.')
# ----------------------------------------------------


# ----------------------------------------------------
# メッセージ未読件数を取得するヘルパー関数 
# ----------------------------------------------------
# ★★★ 修正 2: 未読件数計算ロジックを最終閲覧時刻ベースに変更 ★★★
def get_unread_message_count(user_id):
    """最後にメッセージボードを見た時刻以降の、自分以外の新しいメッセージ件数を取得する。"""
    db = get_db()
    
    # ユーザーの最終閲覧時刻を取得
    cursor = db.execute(
        'SELECT last_message_view FROM "USERS" WHERE id = ?', 
        (user_id,)
    )
    user_data = cursor.fetchone()
    if not user_data or not user_data['last_message_view']:
        # データがない場合は非常に過去の時刻を使用
        last_view_time = '2000-01-01 00:00:00' 
    else:
        last_view_time = user_data['last_message_view']

    # 最終閲覧時刻より新しく、かつ自分以外の投稿をカウント
    cursor = db.execute("""
        SELECT COUNT(id) AS unread_count
        FROM "MESSAGES"
        WHERE 
            user_id != ? AND           -- 自分の投稿ではない
            timestamp > ?              -- 最終閲覧時刻より新しい
    """, (user_id, last_view_time))
    
    return cursor.fetchone()['unread_count']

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


# ----------------------------------------------------
# ホーム画面の処理
# ----------------------------------------------------
@app.route('/')
def index():
    user_id = session.get('user_id') 
    db = get_db()
    cursor = db.cursor()
    
    # ユーザーとタスクを取得（フォーム用）
    # 管理者ユーザーを除外して表示
    cursor.execute('SELECT id, name FROM "USERS" WHERE id != ? ORDER BY id', (ADMIN_ID,))
    users = [dict(row) for row in cursor.fetchall()]
    cursor.execute('SELECT id, title FROM "TASKS" ORDER BY id')
    tasks = [dict(row) for row in cursor.fetchall()]
    
    # ... (タスク記録の取得ロジックは省略) ...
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
    unread_count = get_unread_message_count(user_id) if user_id and user_id != ADMIN_ID else 0
    
    return render_template('index.html', 
                           task_records=current_month_task_records, 
                           near_deadline_tasks=near_deadline_tasks,
                           users=users,
                           tasks=tasks,
                           unread_count=unread_count, 
                           current_user_id=user_id,
                           is_admin=user_id == ADMIN_ID) 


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
TASK_EMOJIS = {
    '洗濯': '👕', 
    'ゴミ捨て': '🗑️', 
    '料理': '🍳', 
    '犬の散歩': '🐕', 
    '買い出し': '🛒', 
    'リビング掃除': '🧹', 
    '風呂掃除': '🛁',
    'トイレ掃除': '🚽',
    'キッチン掃除': '🚰', 
    '外掃除': '🪴',
}
DEFAULT_EMOJI = '💡'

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
        current_user_name = ADMIN_USERNAME 
        task_filter_clause = ""
        filter_params = ()
    else:
        cursor.execute('SELECT name FROM "USERS" WHERE id = ?', (user_id,))
        current_user = cursor.fetchone()
        current_user_name = current_user['name'] if current_user else "不明なユーザー"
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

    # ... (タスクのフィルタリングロジックは省略) ...
    three_days_later = today + timedelta(days=3)
    near_three_day_tasks = []
    overdue_tasks = []
    upcoming_incomplete_tasks = [] 

    for task in all_task_records:
        try:
            task_date = datetime.strptime(task['date'], '%Y-%m-%d').date()
        except ValueError:
            continue
        
        if task['is_done'] == 0:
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
            calendar_data[task_date_str] = '' 
            task_details_by_date[task_date_str] = []

        # カレンダー上のアイコンは、ユーザーに関係なく表示
        if task['is_done'] == 0:
            # 未完了の場合は絵文字をそのまま追加
            calendar_data[task_date_str] += emoji
        else:
            # 完了の場合は取り消し線を付けて追加
            calendar_data[task_date_str] += f'<s>{emoji}</s>'

        task_details_by_date[task_date_str].append({
            'id': task['id'],
            'title': task_title,
            'user_name': task['user_name'], 
            'is_done': task['is_done'],
            'emoji': emoji 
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
                           is_admin=user_id == ADMIN_ID)


# ----------------------------------------------------
# 管理者用機能（タスク管理）
# ----------------------------------------------------
@app.route('/delete_task/<int:task_id>', methods=['POST'])
def delete_task(task_id):
    user_id = session.get('user_id')
    
    if user_id != ADMIN_ID:
        return "管理者権限が必要です。", 403 

    db = get_db()
    
    cursor = db.execute("SELECT title FROM \"TASKS\" WHERE id = ?", (task_id,))
    task_title = cursor.fetchone()
    
    if not task_title:
        return f"タスクID {task_id} は見つかりませんでした。", 404

    db.execute("DELETE FROM \"USER_TASK_RECORDS\" WHERE task_id = ?", (task_id,))
    db.execute("DELETE FROM \"TASKS\" WHERE id = ?", (task_id,))
    db.commit()
    
    return redirect(url_for('admin_tasks')) 

@app.route('/@admin/tasks', methods=['GET'])
def admin_tasks():
    user_id = session.get('user_id')
    
    if user_id != ADMIN_ID:
        return redirect(url_for('index'))

    db = get_db()
    cursor = db.cursor()
    
    cursor.execute('SELECT id, title FROM "TASKS" ORDER BY id')
    db_tasks = [dict(row) for row in cursor.fetchall()]

    tasks_with_emojis = []
    for task in db_tasks:
        current_emoji = TASK_EMOJIS.get(task['title'], DEFAULT_EMOJI)
        tasks_with_emojis.append({
            'id': task['id'],
            'title': task['title'],
            'emoji': current_emoji 
        })

    return render_template('admin_tasks.html', tasks=tasks_with_emojis)


@app.route('/@admin/update_tasks', methods=['POST'])
def admin_update_tasks():
    user_id = session.get('user_id')
    
    if user_id != ADMIN_ID:
        return "管理者権限が必要です。", 403

    db = get_db()
    
    new_task_title = request.form.get('new_task_title', '').strip() 

    for key, value in request.form.items():
        if key.startswith('task_title_'):
            task_id = key.split('_')[-1]
            title = value.strip()
            
            if not title:
                continue
            
            db.execute('UPDATE "TASKS" SET title = ? WHERE id = ?', (title, task_id))

    if new_task_title:
        cursor = db.execute('SELECT id FROM "TASKS" WHERE title = ?', (new_task_title,))
        if cursor.fetchone() is None:
            db.execute('INSERT INTO "TASKS" (title) VALUES (?)', (new_task_title,))
        
    db.commit() 
    
    return redirect(url_for('admin_tasks'))


@app.route('/@admin/users', methods=['GET'])
def admin_users():
    user_id = session.get('user_id')
    
    if user_id != ADMIN_ID:
        return redirect(url_for('index'))

    db = get_db()
    cursor = db.cursor()
    
    cursor.execute('SELECT id, name FROM "USERS" WHERE id != ? ORDER BY id', (ADMIN_ID,))
    users = [dict(row) for row in cursor.fetchall()]

    return render_template('admin_tasks.html', users=users, active_tab='users')


@app.route('/@admin/update_users', methods=['POST'])
def admin_update_users():
    user_id = session.get('user_id')
    
    if user_id != ADMIN_ID:
        return "管理者権限が必要です。", 403

    db = get_db()
    
    new_user_name = request.form.get('new_user_name', '').strip()

    for key, value in request.form.items():
        if key.startswith('user_name_'):
            user_id_to_update = key.split('_')[-1]
            name = value.strip()
            
            if not name:
                continue
            
            db.execute('UPDATE "USERS" SET name = ? WHERE id = ?', (name, user_id_to_update))

    if new_user_name:
        cursor = db.execute('SELECT id FROM "USERS" WHERE name = ?', (new_user_name,))
        if cursor.fetchone() is None:
            db.execute('INSERT INTO "USERS" (name) VALUES (?)', (new_user_name,))
        
    db.commit() 
    
    return redirect(url_for('admin_users'))

# ----------------------------------------------------
# メッセージ画面の処理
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

    # ★★★ 修正 3: GETリクエストの場合、既読処理を実行 ★★★
    # メッセージボードを**開いた時点**の時刻を最終閲覧時刻として記録する = 既読にする
    current_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    db.execute(
        """
        UPDATE "USERS" 
        SET last_message_view = ? 
        WHERE id = ?
        """,
        (current_time, user_id)
    )
    db.commit()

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

# ★★★ アプリ起動前のDB初期化を実行 ★★★
with app.app_context():
    init_db()

if __name__ == '__main__':
    app.run(debug=True)