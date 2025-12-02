import os
from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, LoginManager, login_user, logout_user, login_required, current_user
from flask_bcrypt import Bcrypt
from sqlalchemy import exc 
from sqlalchemy.orm import joinedload 

# --- 1. Configuração Principal ---

app = Flask(__name__)

# Configuração de Segurança: Chave Secreta
app.config['SECRET_KEY'] = 'chave-secreta-para-a-seguranca-da-sessao' 

# Inicializa o Bcrypt (para criptografia de senhas)
bcrypt = Bcrypt(app) 

# Configuração do Banco de Dados
DATABASE_URL = os.environ.get(
    'DATABASE_URL', 
    'postgresql://usuario_local:senha_local@localhost:5432/nome_do_banco_local' 
)

# Correção para URLs do Render
if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False 

# Inicializa o SQLAlchemy
db = SQLAlchemy(app)

# Inicializa o Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login' 
login_manager.login_message = 'Por favor, faça login para acessar esta página.'
login_manager.login_message_category = 'info'


# --- 2. Modelos de Dados (Tabelas) ---

class Usuario(db.Model, UserMixin):
    __tablename__ = 'usuarios'
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    senha_hash = db.Column(db.String(128), nullable=False)
    nome = db.Column(db.String(80))
    registros = db.relationship('RegistroPessoal', backref='usuario', lazy=True)
    
    def get_id(self):
        return str(self.id)

class ApostaCaptura(db.Model):
    __tablename__ = 'dados_captura'
    id = db.Column(db.Integer, primary_key=True)
    jogo = db.Column(db.String, nullable=False)
    data_hora = db.Column(db.String)
    odds_casa = db.Column(db.Float)
    odds_fora = db.Column(db.Float)
    fonte = db.Column(db.String)
    registros_pessoais = db.relationship('RegistroPessoal', backref='aposta_captura', lazy=True)

class RegistroPessoal(db.Model):
    __tablename__ = 'registros_pessoais'
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    aposta_id = db.Column(db.Integer, db.ForeignKey('dados_captura.id'), nullable=False)
    valor_apostado = db.Column(db.Float)
    odds_registrada = db.Column(db.Float)
    status_pessoal = db.Column(db.String(50)) 
    __table_args__ = (db.UniqueConstraint('usuario_id', 'aposta_id', name='_user_aposta_uc'),)


# --- 3. Inicialização e Login ---

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Usuario, int(user_id))

@app.cli.command("init-db")
def init_db():
    with app.app_context():
        db.create_all()
    print("Tabelas criadas na base de dados!")

@app.route('/cadastro', methods=['GET', 'POST'])
def cadastrar():
    if current_user.is_authenticated:
        return redirect(url_for('painel'))
    if request.method == 'POST':
        email = request.form.get('email')
        senha_pura = request.form.get('senha')
        nome = request.form.get('nome')
        
        usuario_existente = db.session.execute(db.select(Usuario).filter_by(email=email)).scalar_one_or_none()
        if usuario_existente:
            flash('Este e-mail já está cadastrado.', 'danger')
            return redirect(url_for('cadastrar'))
        
        senha_hash = bcrypt.generate_password_hash(senha_pura).decode('utf-8')
        novo_usuario = Usuario(email=email, senha_hash=senha_hash, nome=nome)
        db.session.add(novo_usuario)
        db.session.commit()
        
        flash('Cadastro realizado com sucesso!', 'success')
        return redirect(url_for('login'))
        
    return render_template('cadastro.html', titulo='Cadastro')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('painel'))
    if request.method == 'POST':
        email = request.form.get('email')
        senha_pura = request.form.get('senha')
        
        usuario = db.session.execute(db.select(Usuario).filter_by(email=email)).scalar_one_or_none()
        
        if usuario and bcrypt.check_password_hash(usuario.senha_hash, senha_pura):
            login_user(usuario)
            flash(f'Bem-vindo, {usuario.nome}!', 'success')
            return redirect(url_for('painel'))
        else:
            flash('Login inválido.', 'danger')
            
    return render_template('login.html', titulo='Login')

@app.route('/logout')
def logout():
    logout_user()
    flash('Você foi desconectado.', 'info')
    return redirect(url_for('home'))


# --- 4. Rotas Principais ---

@app.route('/capturar-manual', methods=['GET', 'POST'])
@login_required
def capturar_manual():
    if request.method == 'POST':
        try:
            jogo = request.form.get('jogo')
            data_hora = request.form.get('data_hora')
            odds_casa = float(request.form.get('odds_casa').replace(',', '.'))
            odds_fora = float(request.form.get('odds_fora').replace(',', '.'))
            fonte = request.form.get('fonte') or "Manual"

            nova_aposta = ApostaCaptura(
                jogo=jogo, data_hora=data_hora, odds_casa=odds_casa, 
                odds_fora=odds_fora, fonte=fonte
            )
            db.session.add(nova_aposta)
            db.session.commit()
            flash('Aposta salva na Fonte Central!', 'success')
            return redirect(url_for('painel'))
        except Exception as e:
            db.session.rollback()
            flash(f'Erro: {e}', 'danger')
            
    return render_template('capturar_manual.html', titulo='Captura Manual')

@app.route('/registrar-aposta/<int:aposta_id>', methods=['POST'])
@login_required
def registrar_aposta(aposta_id):
    aposta_central = db.session.get(ApostaCaptura, aposta_id)
    if not aposta_central:
        return redirect(url_for('painel'))
        
    registro_existente = db.session.execute(
        db.select(RegistroPessoal).filter_by(usuario_id=current_user.id, aposta_id=aposta_id)
    ).scalar_one_or_none()
    
    if registro_existente:
        return redirect(url_for('gerenciar_aposta', aposta_id=aposta_id))
    
    try:
        novo_registro = RegistroPessoal(
            usuario_id=current_user.id, aposta_id=aposta_id,
            valor_apostado=0.0, odds_registrada=aposta_central.odds_casa,
            status_pessoal='Pendente'
        )
        db.session.add(novo_registro)
        db.session.commit()
        flash('Aposta registrada no seu painel!', 'success')
        return redirect(url_for('gerenciar_aposta', aposta_id=aposta_id))
    except Exception as e:
        db.session.rollback()
        flash(f'Erro: {e}', 'danger')
        return redirect(url_for('painel'))

@app.route('/gerenciar-aposta/<int:aposta_id>', methods=['GET', 'POST'])
@login_required
def gerenciar_aposta(aposta_id):
    registro = db.session.execute(
        db.select(RegistroPessoal)
        .filter_by(usuario_id=current_user.id, aposta_id=aposta_id)
        .options(joinedload(RegistroPessoal.aposta_captura))
    ).scalar_one_or_none()

    if not registro:
        flash('Registro não encontrado.', 'danger')
        return redirect(url_for('painel'))

    if request.method == 'POST':
        if 'excluir' in request.form:
            db.session.delete(registro)
            db.session.commit()
            flash('Registro excluído do seu painel.', 'info')
            return redirect(url_for('painel'))
        
        try:
            registro.status_pessoal = request.form.get('status_pessoal')
            registro.valor_apostado = float(request.form.get('valor_apostado').replace(',', '.'))
            db.session.commit()
            flash('Registro atualizado!', 'success')
            return redirect(url_for('painel'))
        except ValueError:
            flash('Valor inválido.', 'danger')
            
    return render_template('gerenciar_aposta.html', titulo='Gerenciar', 
                           registro=registro, aposta_central=registro.aposta_captura)

@app.route('/')
def home():
    if current_user.is_authenticated:
        return redirect(url_for('painel'))
    return render_template('home.html', titulo='Início')

@app.route('/painel')
@login_required
def painel():
    apostas_centrais = db.session.execute(db.select(ApostaCaptura).order_by(ApostaCaptura.data_hora.desc())).scalars().all()
    registros_pessoais = {
        r.aposta_id: {'status': r.status_pessoal, 'registro_id': r.id}
        for r in current_user.registros
    }
    return render_template('painel.html', titulo='Painel', 
                           apostas_centrais=apostas_centrais, registros_pessoais=registros_pessoais)

if __name__ == '__main__':
    app.run(debug=True)