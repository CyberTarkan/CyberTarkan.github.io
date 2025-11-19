"""
MathArena - Flask Ana Uygulama
9. sınıf düzeyine uygun matematik refleks oyunu platformu
"""
from flask import Flask, render_template, request, jsonify, Response
from flask_cors import CORS
from datetime import datetime
import os
import sys

# Yapılandırma ve modelleri import et
from config import Config
from models import db, User, Score, Achievement, UserAchievement, Room, Round
from rooms import (
    create_room, join_room, leave_room, get_room, start_round, end_round,
    submit_score_to_room, create_sse_generator, cleanup_stale_rooms,
    submit_answer_to_room  # Yeni fonksiyon
)
from game_logic import generate_round, get_random_rule, get_rule_description, RULE_DESCRIPTIONS
from utils import (
    validate_username, validate_difficulty, validate_rule, validate_room_code,
    error_response, success_response, calculate_score
)

app = Flask(__name__)
app.config.from_object(Config)
CORS(app)  # CORS desteği

# Veritabanı başlat
db.init_app(app)

# Achievement tanımları (uygulama başlangıcında DB'ye eklenir)
ACHIEVEMENTS = [
    {'code': 'first_game', 'name': 'İlk Oyun', 'description': 'İlk turu tamamladın!', 'icon': 'first.png'},
    {'code': 'fast_math', 'name': 'Hızlı Matematikçi', 'description': 'Aynı turda 10 doğru cevap verdin', 'icon': 'fast.png'},
    {'code': 'prime_master', 'name': 'Asal Ustası', 'description': 'Asal sayı kuralında 50+ puan aldın', 'icon': 'prime.png'},
    {'code': 'tournament_champ', 'name': 'Turnuva Şampiyonu', 'description': 'Bir turnuvada birinci oldun', 'icon': 'champ.png'},
    {'code': 'no_mistakes', 'name': 'Hata Yok', 'description': 'Bir turda hiç yanlış yapmadın', 'icon': 'perfect.png'},
    {'code': 'time_challenge', 'name': 'Süreye Karşı', 'description': 'Zor modunda 100+ puan aldın', 'icon': 'time.png'},
]

def init_db():
    """Veritabanını başlat ve örnek veriler ekle"""
    with app.app_context():
        # Tabloları oluştur
        db.create_all()
        
        # Achievement'leri ekle (yoksa)
        for ach_data in ACHIEVEMENTS:
            existing = Achievement.query.filter_by(code=ach_data['code']).first()
            if not existing:
                achievement = Achievement(**ach_data)
                db.session.add(achievement)
        
        # Örnek kullanıcılar (yoksa)
        demo_users = [
            {'username': 'ali', 'avatar': 'avatar1.png'},
            {'username': 'ayşe', 'avatar': 'avatar2.png'},
            {'username': 'mehmet', 'avatar': 'avatar3.png'},
        ]
        
        for user_data in demo_users:
            existing = User.query.filter_by(username=user_data['username']).first()
            if not existing:
                user = User(**user_data)
                db.session.add(user)
        
        db.session.commit()
        print("Veritabanı başlatıldı ve örnek veriler eklendi.")

# ==================== ROUTE'LAR ====================

@app.route('/')
def index():
    """Ana sayfa"""
    return render_template('index.html')

@app.route('/play')
def play():
    """Tek oyuncu oyun sayfası"""
    return render_template('play.html')

@app.route('/room/<room_code>')
def room(room_code):
    """Çok oyunculu oda sayfası"""
    return render_template('room.html', room_code=room_code)

@app.route('/scores')
def scores():
    """Skorlar sayfası"""
    return render_template('scores.html')

@app.route('/profile/<username>')
def profile(username):
    """Profil sayfası"""
    return render_template('profile.html', username=username)

@app.route('/tutorial')
def tutorial():
    """Eğitim sayfası"""
    return render_template('tutorial.html')

# ==================== API ENDPOINT'LERİ ====================

@app.route('/api/user', methods=['POST'])
def create_user():
    """Kullanıcı oluştur veya getir"""
    data = request.get_json()
    username = data.get('username', '').strip()
    avatar = data.get('avatar', 'default.png')
    
    if not validate_username(username):
        return error_response('Geçersiz kullanıcı adı (3-20 karakter, alfanumerik)', 400)
    
    user = User.query.filter_by(username=username).first()
    if not user:
        user = User(username=username, avatar=avatar)
        db.session.add(user)
        db.session.commit()
    
    return success_response({'user': user.to_dict()})

@app.route('/api/user/<username>', methods=['GET'])
def get_user(username):
    """Kullanıcı bilgilerini getir"""
    user = User.query.filter_by(username=username).first()
    if not user:
        return error_response('Kullanıcı bulunamadı', 404)
    
    return success_response({'user': user.to_dict()})

@app.route('/api/generate_round', methods=['GET'])
def api_generate_round():
    """Tek oyuncu için tur üret"""
    rule = request.args.get('rule', get_random_rule())
    difficulty = request.args.get('difficulty', 'medium')
    seed = request.args.get('seed', type=int)
    
    if not validate_rule(rule):
        return error_response('Geçersiz kural', 400)
    if not validate_difficulty(difficulty):
        return error_response('Geçersiz zorluk seviyesi', 400)
    
    round_data = generate_round(rule, difficulty, seed)
    return success_response({'round': round_data})

@app.route('/api/submit_answer', methods=['POST'])
def submit_answer():
    """Yarışma modu: İlk doğru yanıtı veren puan alır"""
    data = request.get_json()
    room_code = data.get('room_code', '').upper().strip()
    username = data.get('username')
    question_index = data.get('question_index')
    is_correct = data.get('is_correct')
    round_id = data.get('round_id')
    
    if not validate_room_code(room_code):
        return error_response('Geçersiz oda kodu', 400)
    if not username or not validate_username(username):
        return error_response('Geçersiz kullanıcı adı', 400)
    if question_index is None:
        return error_response('Soru indeksi gerekli', 400)
    
    try:
        # rooms.py'deki submit_answer_to_room fonksiyonunu kullan
        result = submit_answer_to_room(room_code, username, question_index, is_correct, round_id)
        return success_response(result)
    except ValueError as e:
        return error_response(str(e), 400)

@app.route('/api/submit_score', methods=['POST'])
def submit_score():
    """Skor gönder (tek veya çok oyunculu)"""
    data = request.get_json()
    username = data.get('username')
    score = data.get('score', 0)
    correct_count = data.get('correct_count', 0)
    wrong_count = data.get('wrong_count', 0)
    difficulty = data.get('difficulty')
    rule = data.get('rule')
    room_code = data.get('room_code')
    round_id = data.get('round_id')
    
    # Doğrulama
    if not username or not validate_username(username):
        return error_response('Geçersiz kullanıcı adı', 400)
    if not validate_difficulty(difficulty):
        return error_response('Geçersiz zorluk seviyesi', 400)
    if not validate_rule(rule):
        return error_response('Geçersiz kural', 400)
    if score < 0:
        return error_response('Geçersiz skor', 400)
    
    # Kullanıcıyı bul veya oluştur
    user = User.query.filter_by(username=username).first()
    if not user:
        user = User(username=username)
        db.session.add(user)
    
    # Skor kaydı oluştur
    score_record = Score(
        user_id=user.id,
        room_code=room_code,
        round_id=round_id,
        score=score,
        correct_count=correct_count,
        wrong_count=wrong_count,
        difficulty=difficulty,
        rule=rule
    )
    db.session.add(score_record)
    
    # Kullanıcı istatistiklerini güncelle
    user.total_score += score
    user.games_played += 1
    
    # Achievement kontrolü
    new_achievements = check_achievements(user, score, correct_count, wrong_count, difficulty, rule)
    
    db.session.commit()
    
    # Çok oyunculu ise oda skorunu güncelle
    if room_code:
        submit_score_to_room(room_code, username, score)
    
    response_data = {
        'score_id': score_record.id,
        'total_score': user.total_score,
        'new_achievements': [a.to_dict() for a in new_achievements]
    }
    
    return success_response(response_data)

def check_achievements(user, score, correct_count, wrong_count, difficulty, rule):
    """Achievement kontrolü ve kazanma"""
    new_achievements = []
    
    # İlk Oyun
    if user.games_played == 1:
        ach = Achievement.query.filter_by(code='first_game').first()
        if ach and not UserAchievement.query.filter_by(user_id=user.id, achievement_id=ach.id).first():
            ua = UserAchievement(user_id=user.id, achievement_id=ach.id)
            db.session.add(ua)
            new_achievements.append(ach)
    
    # Hızlı Matematikçi
    if correct_count >= 10:
        ach = Achievement.query.filter_by(code='fast_math').first()
        if ach and not UserAchievement.query.filter_by(user_id=user.id, achievement_id=ach.id).first():
            ua = UserAchievement(user_id=user.id, achievement_id=ach.id)
            db.session.add(ua)
            new_achievements.append(ach)
    
    # Asal Ustası
    if rule == 'prime' and score >= 50:
        ach = Achievement.query.filter_by(code='prime_master').first()
        if ach and not UserAchievement.query.filter_by(user_id=user.id, achievement_id=ach.id).first():
            ua = UserAchievement(user_id=user.id, achievement_id=ach.id)
            db.session.add(ua)
            new_achievements.append(ach)
    
    # Hata Yok
    if wrong_count == 0 and correct_count > 0:
        ach = Achievement.query.filter_by(code='no_mistakes').first()
        if ach and not UserAchievement.query.filter_by(user_id=user.id, achievement_id=ach.id).first():
            ua = UserAchievement(user_id=user.id, achievement_id=ach.id)
            db.session.add(ua)
            new_achievements.append(ach)
    
    # Süreye Karşı
    if difficulty == 'hard' and score >= 100:
        ach = Achievement.query.filter_by(code='time_challenge').first()
        if ach and not UserAchievement.query.filter_by(user_id=user.id, achievement_id=ach.id).first():
            ua = UserAchievement(user_id=user.id, achievement_id=ach.id)
            db.session.add(ua)
            new_achievements.append(ach)
    
    return new_achievements

@app.route('/api/create_room', methods=['POST'])
def api_create_room():
    """Oda oluştur"""
    data = request.get_json()
    username = data.get('username')
    room_code = data.get('room_code')  # Opsiyonel özel kod
    
    if not username or not validate_username(username):
        return error_response('Geçersiz kullanıcı adı', 400)
    
    # Rate limiting (basit)
    client_ip = request.remote_addr
    from config import Config
    # Basit kontrol (production'da Redis kullanılmalı)
    
    try:
        room_data = create_room(username, room_code)
        
        # DB'ye kaydet
        user = User.query.filter_by(username=username).first()
        if not user:
            user = User(username=username)
            db.session.add(user)
            db.session.commit()
        
        room_db = Room(code=room_data['code'], host_id=user.id)
        db.session.add(room_db)
        db.session.commit()
        
        return success_response({
            'room_code': room_data['code'],
            'host': username,
            'players': list(room_data['players'])
        })
    except ValueError as e:
        return error_response(str(e), 400)

@app.route('/api/join_room', methods=['POST'])
def api_join_room():
    """Odaya katıl"""
    data = request.get_json()
    room_code = data.get('room_code', '').upper().strip()
    username = data.get('username')
    
    if not validate_room_code(room_code):
        return error_response('Geçersiz oda kodu', 400)
    if not username or not validate_username(username):
        return error_response('Geçersiz kullanıcı adı', 400)
    
    try:
        room_data = join_room(room_code, username)
        return success_response({
            'room_code': room_code,
            'host': room_data['host'],  # Oda sahibi bilgisini de gönder
            'players': list(room_data['players']),
            'status': room_data['status']
        })
    except ValueError as e:
        return error_response(str(e), 400)

@app.route('/api/room/<room_code>', methods=['GET'])
def api_get_room(room_code):
    """Oda bilgilerini getir"""
    room_data = get_room(room_code)
    if not room_data:
        return error_response('Oda bulunamadı', 404)
    
    return success_response({
        'room_code': room_code,
        'host': room_data['host'],
        'players': list(room_data['players']),
        'status': room_data['status'],
        'scores': room_data.get('scores', {})
    })

@app.route('/api/start_round', methods=['POST'])
def api_start_round():
    """Tur başlat (oda sahibi)"""
    data = request.get_json()
    room_code = data.get('room_code', '').upper().strip()
    username = data.get('username')
    rule = data.get('rule', get_random_rule())
    difficulty = data.get('difficulty', 'medium')
    try:
        stage_count = int(data.get('stage_count', Config.DEFAULT_STAGE_TARGET))
    except (TypeError, ValueError):
        stage_count = Config.DEFAULT_STAGE_TARGET
    
    if not validate_room_code(room_code):
        return error_response('Geçersiz oda kodu', 400)
    if not validate_rule(rule):
        return error_response('Geçersiz kural', 400)
    if not validate_difficulty(difficulty):
        return error_response('Geçersiz zorluk seviyesi', 400)
    
    stage_count = max(Config.MIN_STAGE_TARGET, min(Config.MAX_STAGE_TARGET, stage_count))
    
    room_data = get_room(room_code)
    if not room_data:
        return error_response('Oda bulunamadı', 404)
    if room_data['host'] != username:
        return error_response('Sadece oda sahibi tur başlatabilir', 403)
    
    try:
        round_info = start_round(room_code, rule, difficulty, stage_count)
        
        # DB'ye kaydet
        room_db = Room.query.filter_by(code=room_code).first()
        if room_db:
            round_db = Round(
                room_code=room_code,
                rule=rule,
                difficulty=difficulty,
                seed=round_info['seed'],
                duration=round_info['duration']
            )
            db.session.add(round_db)
            db.session.commit()
            round_info['round_id'] = round_db.id
        
        return success_response({'round': round_info})
    except ValueError as e:
        return error_response(str(e), 400)

@app.route('/api/end_round', methods=['POST'])
def api_end_round():
    """Tur bitir"""
    data = request.get_json()
    room_code = data.get('room_code', '').upper().strip()
    
    if not validate_room_code(room_code):
        return error_response('Geçersiz oda kodu', 400)
    
    end_round(room_code)
    return success_response({'message': 'Tur bitti'})

@app.route('/events/<room_code>')
def sse_events(room_code):
    """Server-Sent Events endpoint (SSE)"""
    print(f"[DEBUG] SSE endpoint çağrıldı: room_code={room_code}")
    
    if not validate_room_code(room_code):
        return error_response('Geçersiz oda kodu', 400)
    
    def generate():
        print(f"[DEBUG] SSE generator başlatılıyor: {room_code}")
        try:
            for event in create_sse_generator(room_code):
                yield event
        except Exception as e:
            print(f"[DEBUG] SSE generator hatası: {e}")
            import traceback
            traceback.print_exc()
    
    response = Response(
        generate(),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',  # Nginx için
            'Connection': 'keep-alive',
            'Access-Control-Allow-Origin': '*',  # CORS için
            'Access-Control-Allow-Headers': 'Cache-Control'
        }
    )
    print(f"[DEBUG] SSE response oluşturuldu: {room_code}")
    return response

@app.route('/api/scores', methods=['GET'])
def api_scores():
    """Skor listesi (liderboard)"""
    limit = request.args.get('limit', type=int, default=50)
    room_code = request.args.get('room_code')
    
    query = Score.query.order_by(Score.score.desc())
    if room_code:
        query = query.filter_by(room_code=room_code)
    
    scores = query.limit(limit).all()
    return success_response({
        'scores': [s.to_dict() for s in scores]
    })

@app.route('/api/achievements', methods=['GET'])
def api_achievements():
    """Tüm achievement'leri listele"""
    achievements = Achievement.query.all()
    return success_response({
        'achievements': [a.to_dict() for a in achievements]
    })

@app.route('/api/user/<username>/achievements', methods=['GET'])
def api_user_achievements(username):
    """Kullanıcının achievement'lerini getir"""
    user = User.query.filter_by(username=username).first()
    if not user:
        return error_response('Kullanıcı bulunamadı', 404)
    
    user_achievements = UserAchievement.query.filter_by(user_id=user.id).all()
    return success_response({
        'achievements': [ua.to_dict() for ua in user_achievements]
    })

@app.route('/api/rules', methods=['GET'])
def api_rules():
    """Tüm kuralları ve açıklamalarını getir"""
    return success_response({
        'rules': {code: desc for code, desc in RULE_DESCRIPTIONS.items()}
    })

# ==================== BAŞLATMA ====================

if __name__ == '__main__':
    # Veritabanı başlat (ilk çalıştırmada)
    if len(sys.argv) > 1 and sys.argv[1] == '--init-db':
        init_db()
        print("Veritabanı başlatıldı. Uygulamayı çalıştırmak için: python app.py")
    else:
        # Veritabanı yoksa oluştur
        with app.app_context():
            if not os.path.exists(app.config['SQLALCHEMY_DATABASE_URI'].replace('sqlite:///', '')):
                init_db()
        
        # Eski odaları temizle
        cleanup_stale_rooms()
        
        # Uygulamayı çalıştır
        app.run(debug=True, host='0.0.0.0', port=5000)
