from flask import Flask, request, jsonify, render_template
import sqlite3
from datetime import datetime, time, timedelta
import os
import json
from contextlib import contextmanager

app = Flask(__name__)

# Путь к базе данных
DATABASE = 'computers_stats.db'
SETTINGS_FILE = 'pc_settings.json'

def init_db():
    """Инициализация базы данных"""
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS computer_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pc_name TEXT NOT NULL,
                boot_time TEXT NOT NULL,
                ip_address TEXT
            )
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_pc_name ON computer_logs(pc_name)
        ''')
        cursor.execute('''
            CREATE INDEX IF NOT EXISTS idx_boot_time ON computer_logs(boot_time)
        ''')
        conn.commit()

@contextmanager
def get_db():
    """Контекстный менеджер для работы с базой данных"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()

def load_pc_settings():
    """Загружает настройки ПК из файла"""
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_pc_settings(settings):
    """Сохраняет настройки ПК в файл"""
    try:
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print(f"Ошибка сохранения настроек: {e}")
        return False

def get_display_name(original_name, settings):
    """Возвращает отображаемое имя ПК из настроек"""
    for key, value in settings.items():
        if value.get('original_name') == original_name:
            return key
    return original_name

def calculate_delay(boot_time_str, pc_name):
    """Рассчитывает опоздание в минутах с учетом индивидуальных настроек ПК"""
    try:
        # Парсим время включения
        boot_dt = datetime.strptime(boot_time_str, '%d.%m.%Y %H:%M:%S')
        
        # Загружаем настройки ПК
        settings = load_pc_settings()
        
        # Ищем настройки по оригинальному имени ПК
        pc_config = None
        for key, value in settings.items():
            if value.get('original_name') == pc_name:
                pc_config = value
                break
        
        if pc_config:
            start_hour = pc_config.get('start_hour', 9)
            start_minute = pc_config.get('start_minute', 0)
        else:
            start_hour = 9
            start_minute = 0
        
        target_dt = datetime.combine(boot_dt.date(), time(start_hour, start_minute, 0))
        
        if boot_dt <= target_dt:
            return 0
        else:
            delay_minutes = int((boot_dt - target_dt).total_seconds() / 60)
            return delay_minutes
    except Exception as e:
        print(f"Ошибка расчета опоздания: {e}")
        return None

@app.route('/log', methods=['GET', 'POST'])
def log_data():
    """Принимает данные от ПК"""
    print("=" * 50)
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Получен запрос на /log")
    print(f"Метод: {request.method}")
    print(f"IP адрес: {request.remote_addr}")
    
    try:
        if request.method == 'GET':
            return jsonify({"status": "success", "message": "Сервер работает"}), 200
        
        pc_name = None
        
        # Пробуем получить данные разными способами
        if request.is_json:
            data = request.get_json()
            pc_name = data.get('pc_name')
        elif request.form:
            pc_name = request.form.get('pc_name')
        else:
            raw_data = request.get_data(as_text=True)
            if '=' in raw_data:
                params = dict(x.split('=') for x in raw_data.split('&') if '=' in x)
                pc_name = params.get('pc_name')
        
        if not pc_name:
            pc_name = 'Unknown'
        
        # Фиксируем время на сервере
        now = datetime.now()
        boot_time_str = now.strftime('%d.%m.%Y %H:%M:%S')
        
        print(f"Обработано: ПК={pc_name}, Время={boot_time_str}")
        
        # Сохраняем в базу данных
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO computer_logs (pc_name, boot_time, ip_address)
                VALUES (?, ?, ?)
            ''', (pc_name, boot_time_str, request.remote_addr))
            conn.commit()
        
        print(f"✅ Успешно сохранено: {pc_name} | {boot_time_str}")
        print("=" * 50)
        
        return jsonify({
            "status": "success", 
            "message": "Данные сохранены",
            "data": {
                "pc_name": pc_name,
                "boot_time": boot_time_str
            }
        }), 200
    
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/')
def index():
    """Главная страница с веб-интерфейсом"""
    try:
        return render_template('dashboard.html')
    except Exception as e:
        print(f"Ошибка при загрузке шаблона: {e}")
        return f"<h1>Ошибка загрузки шаблона</h1><p>{str(e)}</p>", 500

@app.route('/api/stats/<date_str>')
def get_stats(date_str):
    """API для получения статистики за конкретную дату"""
    try:
        # Парсим запрошенную дату
        requested_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        date_for_query = requested_date.strftime('%d.%m.%Y')
        
        print(f"Ищем записи за: {date_for_query}")
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            # Получаем все записи за указанную дату
            cursor.execute('''
                SELECT pc_name, boot_time, ip_address
                FROM computer_logs 
                WHERE boot_time LIKE ?
                ORDER BY boot_time ASC
            ''', (f'{date_for_query}%',))
            
            all_logs = [dict(row) for row in cursor.fetchall()]
            
            print(f"Найдено записей: {len(all_logs)}")
            
            # Загружаем настройки для отображения имен
            settings = load_pc_settings()
            
            # Собираем только ПЕРВОЕ включение по каждому ПК за день
            first_boot_by_pc = {}
            
            for log in all_logs:
                original_name = log['pc_name']
                
                # Получаем отображаемое имя ПК из настроек (если есть)
                display_name = get_display_name(original_name, settings)
                
                # Сохраняем только самое раннее включение
                if original_name not in first_boot_by_pc:
                    delay = calculate_delay(log['boot_time'], original_name)
                    first_boot_by_pc[original_name] = {
                        'display_name': display_name,
                        'original_name': original_name,
                        'boot_time': log['boot_time'],
                        'delay_minutes': delay
                    }
            
            # Разделяем на опоздавших и вовремя
            late_pcs = []
            ontime_pcs = []
            
            for pc_name, pc_data in first_boot_by_pc.items():
                if pc_data['delay_minutes'] > 0:
                    late_pcs.append({
                        'pc_name': pc_data['display_name'],
                        'original_name': pc_data['original_name'],
                        'boot_time': pc_data['boot_time'],
                        'delay_minutes': pc_data['delay_minutes']
                    })
                else:
                    ontime_pcs.append({
                        'pc_name': pc_data['display_name'],
                        'original_name': pc_data['original_name'],
                        'boot_time': pc_data['boot_time']
                    })
            
            # Сортируем опоздавших по времени опоздания
            late_pcs.sort(key=lambda x: x['delay_minutes'], reverse=True)
            
            result = {
                'date': date_str,
                'late_pcs': late_pcs,
                'ontime_pcs': ontime_pcs,
                'total': len(first_boot_by_pc),
                'late_count': len(late_pcs),
                'ontime_count': len(ontime_pcs)
            }
            
            print(f"Результат: опоздавших={len(late_pcs)}, вовремя={len(ontime_pcs)}")
            
            return jsonify(result)
            
    except Exception as e:
        print(f"Ошибка API: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/monthly_stats/<year>/<month>')
def get_monthly_stats(year, month):
    """API для получения статистики опозданий за конкретный месяц"""
    try:
        year = int(year)
        month = int(month)
        
        # Формируем начало и конец месяца
        start_date = datetime(year, month, 1)
        if month == 12:
            end_date = datetime(year + 1, 1, 1) - timedelta(days=1)
        else:
            end_date = datetime(year, month + 1, 1) - timedelta(days=1)
        
        print(f"Ищем записи за {start_date.strftime('%Y-%m-%d')} - {end_date.strftime('%Y-%m-%d')}")
        
        with get_db() as conn:
            cursor = conn.cursor()
            
            # Получаем все записи за указанный месяц
            cursor.execute('''
                SELECT pc_name, boot_time
                FROM computer_logs 
                WHERE DATE(
                    SUBSTR(boot_time, 7, 4) || '-' || 
                    SUBSTR(boot_time, 4, 2) || '-' || 
                    SUBSTR(boot_time, 1, 2)
                ) BETWEEN ? AND ?
                ORDER BY boot_time ASC
            ''', (start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d')))
            
            all_logs = [dict(row) for row in cursor.fetchall()]
            
            print(f"Найдено записей: {len(all_logs)}")
            
            # Загружаем настройки для отображения имен
            settings = load_pc_settings()
            
            # Собираем статистику по дням для каждого ПК (только первое включение в день)
            pc_stats = {}
            
            for log in all_logs:
                original_name = log['pc_name']
                
                # Получаем отображаемое имя
                display_name = get_display_name(original_name, settings)
                
                # Извлекаем дату из boot_time
                boot_date_str = log['boot_time'].split(' ')[0]  # DD.MM.YYYY
                day, month_str, year_str = boot_date_str.split('.')
                date_obj = datetime(int(year_str), int(month_str), int(day))
                date_key = date_obj.strftime('%Y-%m-%d')
                
                # Рассчитываем опоздание
                delay = calculate_delay(log['boot_time'], original_name)
                
                if original_name not in pc_stats:
                    pc_stats[original_name] = {
                        'display_name': display_name,
                        'late_days': [],
                        'total_late_count': 0
                    }
                
                # Проверяем, не было ли уже опоздания в этот день
                existing_day = next((d for d in pc_stats[original_name]['late_days'] if d['date'] == date_key), None)
                
                # Если опоздал и еще не было записи за этот день
                if delay > 0 and not existing_day:
                    pc_stats[original_name]['late_days'].append({
                        'date': date_key,
                        'delay_minutes': delay,
                        'boot_time': log['boot_time']
                    })
                    pc_stats[original_name]['total_late_count'] += 1
            
            # Преобразуем в список для отображения
            monthly_stats = []
            for pc_name, pc_data in pc_stats.items():
                monthly_stats.append({
                    'pc_name': pc_data['display_name'],
                    'original_name': pc_name,
                    'late_count': pc_data['total_late_count'],
                    'late_days': sorted(pc_data['late_days'], key=lambda x: x['date'])
                })
            
            # Сортируем по количеству опозданий
            monthly_stats.sort(key=lambda x: x['late_count'], reverse=True)
            
            return jsonify({
                'stats': monthly_stats,
                'period': {
                    'year': year,
                    'month': month,
                    'start': start_date.strftime('%d.%m.%Y'),
                    'end': end_date.strftime('%d.%m.%Y')
                }
            })
            
    except Exception as e:
        print(f"Ошибка API monthly_stats: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@app.route('/api/available_months')
def get_available_months():
    """Возвращает список месяцев, за которые есть данные"""
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT DISTINCT 
                    SUBSTR(boot_time, 7, 4) as year,
                    SUBSTR(boot_time, 4, 2) as month
                FROM computer_logs 
                ORDER BY year DESC, month DESC
            ''')
            months = [{'year': int(row['year']), 'month': int(row['month'])} for row in cursor.fetchall()]
            return jsonify({'months': months})
    except Exception as e:
        print(f"Ошибка: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/pc_settings', methods=['GET'])
def get_pc_settings():
    """Возвращает настройки всех ПК"""
    try:
        settings = load_pc_settings()
        # Получаем список всех уникальных ПК из базы
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT DISTINCT pc_name FROM computer_logs ORDER BY pc_name')
            all_pcs = [row['pc_name'] for row in cursor.fetchall()]
        
        return jsonify({'settings': settings, 'all_pcs': all_pcs})
    except Exception as e:
        print(f"Ошибка: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/pc_settings', methods=['POST'])
def update_pc_settings():
    """Обновляет настройки ПК"""
    try:
        data = request.get_json()
        new_settings = data.get('settings', {})
        
        # Сохраняем настройки
        if save_pc_settings(new_settings):
            return jsonify({'status': 'success', 'message': 'Настройки сохранены'})
        else:
            return jsonify({'status': 'error', 'message': 'Ошибка сохранения'}), 500
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/test', methods=['GET'])
def test():
    """Тестовый эндпоинт для проверки работы сервера"""
    return jsonify({
        'status': 'ok',
        'message': 'Сервер работает',
        'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    })

if __name__ == '__main__':
    # Создаем папку для шаблонов, если её нет
    if not os.path.exists('templates'):
        os.makedirs('templates')
        print("Создана папка templates")
    
    # Инициализируем базу данных
    init_db()
    print("=" * 60)
    print("🚀 СЕРВЕР ЗАПУЩЕН")
    print("=" * 60)
    print(f"📅 Дата и время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"🌐 Адрес: http://0.0.0.0:8085")
    print(f"📁 База данных: {DATABASE}")
    print("=" * 60)
    
    # Запускаем сервер
    app.run(host='0.0.0.0', port=8085, debug=True)