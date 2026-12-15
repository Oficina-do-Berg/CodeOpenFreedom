# -*- coding: utf-8 -*-
"""
CodeOpen - Interface CLI
by OFICINA-DO-BERG
"""

import os
import sys
import time
import io
from pathlib import Path
from utils.keyboard import key_available, raw_terminal, read_key, flush_keys

# Permite rodar este arquivo de qualquer diretório de trabalho
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Configurar UTF-8 para Windows
if sys.platform == 'win32':
    os.system('chcp 65001 >nul 2>&1')
    # Forçar UTF-8 no stdout
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    else:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from core import Config, ConnectionManager, OpenCodeManager, IPRotator, LogMonitor, Orchestrator
from utils.logger import get_logger

logger = get_logger(__name__)

# Detectar suporte ANSI
if os.name == 'nt':
    USE_ANSI = os.environ.get('WT_SESSION') or os.environ.get('TERM_PROGRAM') == 'vscode'
else:
    USE_ANSI = sys.stdout.isatty() and os.environ.get('TERM', '') != 'dumb'

# Cores
if USE_ANSI:
    RED = '\033[91m'
    BOLD_RED = '\033[1;91m'
    WHITE = '\033[97m'
    DIM_WHITE = '\033[2;37m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BOLD_YELLOW = '\033[1;93m'
    RESET = '\033[0m'
else:
    RED = BOLD_RED = WHITE = DIM_WHITE = GREEN = YELLOW = BOLD_YELLOW = RESET = ''

LOGO = """
    ██████╗ ██████╗ ██████╗ ███████╗ ██████╗ ██████╗ ███████╗███╗   ██╗
   ██╔════╝██╔═══██╗██╔══██╗██╔════╝██╔═══██╗██╔══██╗██╔════╝████╗  ██║
   ██║     ██║   ██║██║  ██║█████╗  ██║   ██║██████╔╝█████╗  ██╔██╗ ██║
   ██║     ██║   ██║██║  ██║██╔══╝  ██║   ██║██╔═══╝ ██╔══╝  ██║╚██╗██║
   ╚██████╗╚██████╔╝██████╔╝███████╗╚██████╔╝██║     ███████╗██║ ╚████║
    ╚═════╝ ╚═════╝ ╚═════╝ ╚══════╝ ╚═════╝ ╚═╝     ╚══════╝╚═╝  ╚═══╝
                                            by OFICINA-DO-BERG
"""

# Traduções
TRANSLATIONS = {
    'pt': {
        'connection': 'Conexao', 'ip': 'IP', 'opencode': 'OpenCode',
        'monitor': 'Monitor', 'rotations': 'Rotacoes',
        'disconnected': 'Desconectado', 'active': 'ATIVO',
        'stopped': 'PARADO', 'inactive': 'INATIVO',
        'unlocking': 'DESBLOQUEANDO...',
        'new_chat': 'NOVA CONVERSA (IP NOVO + SESSÃO NOVA)',
        'start_opencode': 'INICIAR OPENCODE',
        'stop_opencode': 'PARAR OPENCODE',
        'rotate_ip': 'ROTACIONAR IP',
        'deep_reset': 'RESET PROFUNDO',
        'help': 'AJUDA',
        'help_title': 'AJUDA - COMO USAR O CODEOPEN',
        'exit': 'SAIR',
        'navigate': 'Use W/S ou ↑/↓ | ENTER | ESC para sair',
        'press_key': 'Pressione qualquer tecla'
    },
    'en': {
        'connection': 'Connection', 'ip': 'IP', 'opencode': 'OpenCode',
        'monitor': 'Monitor', 'rotations': 'Rotations',
        'disconnected': 'Disconnected', 'active': 'ACTIVE',
        'stopped': 'STOPPED', 'inactive': 'INACTIVE',
        'unlocking': 'UNLOCKING...',
        'new_chat': 'NEW CHAT (NEW IP + NEW SESSION)',
        'start_opencode': 'START OPENCODE',
        'stop_opencode': 'STOP OPENCODE',
        'rotate_ip': 'ROTATE IP',
        'deep_reset': 'DEEP RESET',
        'help': 'HELP',
        'help_title': 'HELP - HOW TO USE CODEOPEN',
        'exit': 'EXIT',
        'navigate': 'Use W/S or ↑/↓ | ENTER | ESC to exit',
        'press_key': 'Press any key'
    }
}


class CodeOpenCLI:
    def __init__(self, lang='pt'):
        self.config = Config()
        self.opencode = OpenCodeManager(self.config)
        self.connection = ConnectionManager(self.config, self.opencode)  # Passar opencode!
        self.rotator = IPRotator(self.connection, self.config, self.opencode)
        self.monitor = LogMonitor(self.config)
        self.orchestrator = Orchestrator(
            self.connection, self.opencode, self.rotator,
            self.monitor, self.config
        )
        self.current_option = 0
        # idioma desconhecido (ex.: .language editado à mão) cai no padrão
        self.lang = lang if lang in TRANSLATIONS else 'pt'
        self.update_menu_options()
    
    def update_menu_options(self):
        t = TRANSLATIONS[self.lang]
        is_unlocking = getattr(self.orchestrator, 'is_unlocking', False)
        is_running = self.opencode.is_running(only_dir=self.orchestrator.working_dir)

        if is_unlocking:
            toggle_label = t['unlocking']
        elif is_running:
            toggle_label = t['stop_opencode']
        else:
            toggle_label = t['start_opencode']
        
        self.menu_options = [
            (toggle_label, self.toggle_opencode),
            (t['new_chat'], self.new_chat),
            (t['rotate_ip'], self.rotate_ip),
            (t['deep_reset'], self.deep_reset),
            (t['help'], self.show_help),
            (t['exit'], self.exit_app)
        ]
        if self.current_option >= len(self.menu_options):
            self.current_option = 0
    
    def t(self, key):
        return TRANSLATIONS[self.lang].get(key, key)
    
    def clear_screen(self):
        if USE_ANSI:
            print('\033[2J\033[H', end='', flush=True)
        else:
            os.system('cls' if os.name == 'nt' else 'clear')
    
    def draw_screen(self):
        self.clear_screen()
        print(f"{RED}{LOGO}{RESET}")
        print()
        
        status = self.orchestrator.get_status()
        conn = status['connection']
        
        print(f"  {WHITE}{self.t('connection')}: {RESET}", end='')
        if conn['connected']:
            print(f"{RED}{conn['method']} - {conn['ip']}{RESET}")
        else:
            print(f"{DIM_WHITE}{self.t('disconnected')}{RESET}")
        
        print(f"  {WHITE}{self.t('opencode')}: {RESET}", end='')
        if status.get('is_unlocking'):
            print(f"{BOLD_YELLOW}{self.t('unlocking')} (Rotacionando IP e Retomando){RESET}")
        else:
            print(f"{RED if status['opencode_running'] else DIM_WHITE}{self.t('active') if status['opencode_running'] else self.t('stopped')}{RESET}")
        
        print(f"  {WHITE}{self.t('monitor')}: {RESET}", end='')
        print(f"{RED if status['monitoring'] else DIM_WHITE}{self.t('active') if status['monitoring'] else self.t('inactive')}{RESET}")
        
        print(f"  {WHITE}{self.t('rotations')}: {RED}{status['rotation_count']}{RESET}")
        print()
        print(f"{DIM_WHITE}{'─' * 70}{RESET}")
        print()
        
        for i, (label, _) in enumerate(self.menu_options):
            if i == self.current_option:
                print(f"  {RED}>{RESET} {BOLD_RED}[ {label} ]{RESET}")
            else:
                print(f"    {DIM_WHITE}[ {label} ]{RESET}")
        
        print()
        print(f"  {DIM_WHITE}{self.t('navigate')}{RESET}")
    
    def get_key(self):
        if key_available():
            key = read_key()
            if key == b'\r':
                flush_keys()
                return 'enter'
            if key == b'\x1b':
                flush_keys()
                return 'esc'
            if key in (b'\x00H', b'\xe0H'):
                flush_keys()
                return 'up'
            if key in (b'\x00P', b'\xe0P'):
                flush_keys()
                return 'down'
            if key.upper() == b'W':
                flush_keys()
                return 'up'
            if key.upper() == b'S':
                flush_keys()
                return 'down'
            flush_keys()
        
        return None
    
    def main_menu(self):
        last_option = -1
        last_state = None
        
        while True:
            status = self.orchestrator.get_status()
            current_state = (
                status['opencode_running'],
                status['monitoring'],
                status.get('is_unlocking', False),
                status['connection']['connected'],
                status['connection'].get('ip', ''),
                status['rotation_count']
            )

            if current_state != last_state:
                self.update_menu_options()
                last_state = current_state
                self.draw_screen()
                last_option = self.current_option
            
            if self.current_option != last_option:
                self.draw_screen()
                last_option = self.current_option
            
            key = self.get_key()
            
            if key == 'up':
                self.current_option = (self.current_option - 1) % len(self.menu_options)
            elif key == 'down':
                self.current_option = (self.current_option + 1) % len(self.menu_options)
            elif key == 'enter':
                _, action = self.menu_options[self.current_option]
                if action == self.exit_app:
                    action()
                    return
                action()
                last_option = -1
            elif key == 'esc':
                self.exit_app()
                return
            
            time.sleep(0.05)
    
    def toggle_opencode(self):
        if getattr(self.orchestrator, 'is_unlocking', False):
            self.clear_screen()
            print(f"\n  {YELLOW}Aguarde: O desbloqueio automático e a rotação de IP já estão em andamento!{RESET}\n")
            print(f"  {DIM_WHITE}O OpenCode será reaberto automaticamente na conversa atual assim que o IP for trocado.{RESET}\n")
            time.sleep(2)
            self.update_menu_options()
            return

        self.clear_screen()
        is_running = self.opencode.is_running(only_dir=self.orchestrator.working_dir)
        
        if is_running:
            print(f"\n  {WHITE}Parando OpenCode e Monitoramento...{RESET}\n")
            self.orchestrator.stop_flow()
            print(f"  {RED}OK - OpenCode e Monitoramento encerrados{RESET}\n")
        else:
            if self.orchestrator.monitor.is_monitoring():
                self.orchestrator.monitor.stop()
            print(f"\n  {WHITE}Iniciando OpenCode com Rotação Automática (WARP)...{RESET}\n")
            success = self.orchestrator.start_full_flow()
            if success:
                print(f"  {RED}OK - OpenCode iniciado com sucesso!{RESET}")
                print(f"  {DIM_WHITE}Modo automático ativo: o IP trocará sozinho ao atingir limites.{RESET}\n")
            else:
                if not self.connection.check_warp_installed():
                    print(f"  {RED}ERRO: Cloudflare WARP não foi encontrado!{RESET}")
                    print(f"  {WHITE}Baixe e instale gratuitamente em: {RED}https://1.1.1.1/{RESET}\n")
                elif not self.opencode.find_opencode():
                    print(f"  {RED}ERRO: OpenCode não foi encontrado!{RESET}")
                    print(f"  {WHITE}Instale com: {RED}npm install -g @opencode/cli{RESET}\n")
                else:
                    print(f"  {RED}ERRO: Falha ao estabelecer conexão com o proxy WARP.{RESET}")
                    if os.name == 'nt':
                        print(f"  {WHITE}Certifique-se de que o aplicativo Cloudflare WARP está ABERTO e LIGADO.{RESET}")
                    else:
                        print(f"  {WHITE}Verifique se warp-cli funciona e se esta versão aceita o modo proxy local.{RESET}")
                    print(f"  {DIM_WHITE}Verifique também os logs em ~/.opencode-infinity-simple/logs/{RESET}\n")
        
        print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        read_key(blocking=True)
        self.update_menu_options()
    
    def new_chat(self):
        """Opção 1 do main (fresh start): IP novo + sessão nova.

        A cota gratuita é por modelo; uma conversa nova usa o modelo padrão,
        que costuma ter cota mesmo quando o modelo da conversa antiga
        esgotou. É por isso que no main "clicar já desbloqueia".
        """
        if getattr(self.orchestrator, 'is_unlocking', False):
            self.clear_screen()
            print(f"\n  {YELLOW}Aguarde: O desbloqueio automático e a rotação de IP já estão em andamento!{RESET}\n")
            time.sleep(2)
            self.update_menu_options()
            return

        self.clear_screen()
        is_running = self.opencode.is_running(only_dir=self.orchestrator.working_dir)

        if is_running:
            print(f"\n  {WHITE}Parando OpenCode e Monitoramento para a conversa nova...{RESET}\n")
            self.orchestrator.stop_flow()

        print(f"\n  {WHITE}Iniciando CONVERSA NOVA com IP novo (padrão do main)...{RESET}\n")
        success = self.orchestrator.start_full_flow(fresh=True)
        if success:
            print(f"  {RED}OK - Conversa nova aberta com IP novo!{RESET}")
            print(f"  {DIM_WHITE}A conversa antiga continua guardada: use INICIAR OPENCODE para voltar a ela.{RESET}\n")
        else:
            print(f"  {RED}ERRO: Falha ao abrir a conversa nova.{RESET}")
            print(f"  {DIM_WHITE}Verifique os logs em ~/.opencode-infinity-simple/logs/{RESET}\n")

        print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        read_key(blocking=True)
        self.update_menu_options()

    def rotate_ip(self):
        if getattr(self.orchestrator, 'is_unlocking', False):
            self.clear_screen()
            print(f"\n  {YELLOW}Aguarde: Um desbloqueio e rotação de IP já estão em andamento!{RESET}\n")
            time.sleep(2)
            self.update_menu_options()
            return

        self.clear_screen()
        print(f"\n  {WHITE}Rotacionando IP via WARP...{RESET}\n")
        self.monitor.stop()
        was_running = self.opencode.is_running(only_dir=self.orchestrator.working_dir)
        if was_running:
            print(f"  {DIM_WHITE}Pausando OpenCode temporariamente para troca de rota...{RESET}")
            self.opencode.stop()
        
        success = self.rotator.rotate()
        if success:
            self.orchestrator.reset_streak()
            print(f"\n  {RED}OK - IP rotacionado com sucesso!{RESET}")
            if self.opencode.supports_service():
                self.opencode.restart_service(self.connection.proxy_url)
            if was_running:
                print(f"  {WHITE}Reiniciando OpenCode com o novo IP...{RESET}")
                self.opencode.start(
                    proxy_url=self.connection.proxy_url,
                    continue_session=True
                )
                if self.config.get('auto_rotate', True):
                    self.monitor.start()
        else:
            print(f"\n  {DIM_WHITE}ERRO - Falha na rotação. Verifique os logs.{RESET}")
            if was_running:
                self.opencode.start(
                    proxy_url=self.connection.proxy_url,
                    continue_session=True
                )
                if self.config.get('auto_rotate', True):
                    self.monitor.start()
        
        print(f"\n  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        read_key(blocking=True)
        self.update_menu_options()
    
    def deep_reset(self):
        if getattr(self.orchestrator, 'is_unlocking', False):
            self.clear_screen()
            print(f"\n  {YELLOW}Aguarde: Um desbloqueio e rotação de IP já estão em andamento!{RESET}\n")
            time.sleep(2)
            self.update_menu_options()
            return

        self.clear_screen()
        print(f"\n  {BOLD_RED}RESET PROFUNDO{RESET}")
        print(f"  {DIM_WHITE}{'─' * 60}{RESET}\n")
        print(f"  {WHITE}O que vai acontecer (Padrão Original C++):{RESET}\n")
        print(f"  {WHITE}1. Parar OpenCode (se estiver rodando){RESET}")
        print(f"  {WHITE}2. Arquivar bancos de dados e storage{RESET}")
        print(f"  {WHITE}3. Fazer backup e deletar tokens de autenticação{RESET}")
        if os.name == 'nt':
            print(f"  {WHITE}4. Remover snapshots DPAPI (impede restauração de sessão){RESET}")
        else:
            print(f"  {WHITE}4. Remover snapshots locais de autenticação{RESET}")
        print(f"  {WHITE}5. Limpar pasta de cache ({self.opencode.get_cache_folder()}){RESET}")
        print(f"  {WHITE}6. Rotacionar IP e renovar registro via WARP{RESET}\n")
        print(f"  {RED}IMPORTANTE:{RESET}")
        print(f"  {DIM_WHITE}- Seus chats ficam salvos em: {self.opencode._desktop_dir() / 'opencode_chats_archiviate'}{RESET}")
        print(f"  {DIM_WHITE}- Backup dos tokens em: {self.opencode.get_auth_backup_root()}{RESET}")
        print(f"  {DIM_WHITE}- Você precisará fazer login novamente no OpenCode{RESET}\n")
        print(f"  {RED}Confirmar? (S/N ou Y/N):{RESET} ", end='', flush=True)
        
        key = read_key(blocking=True).upper()
        print()
        
        if key in (b'S', b'Y'):
            print(f"\n  {WHITE}Executando deep reset completo...{RESET}\n")
            self.monitor.stop()
            if self.opencode.is_running():
                self.opencode.stop()
            self.opencode.stop_service()

            success = self.rotator.rotate(deep_reset=True)
            if success:
                print(f"\n  {RED}SUCESSO!{RESET}")
                print(f"  {WHITE}Chats arquivados em: {self.opencode._desktop_dir() / 'opencode_chats_archiviate'}{RESET}")
                print(f"  {WHITE}Cache limpo e novo registro WARP ativo com IP novo.{RESET}\n")

                if self.opencode.supports_service():
                    self.opencode.restart_service(self.connection.proxy_url)

                print(f"  {WHITE}Reabrindo o OpenCode...{RESET}")
                if self.opencode.start(
                    proxy_url=self.connection.proxy_url,
                    continue_session=False
                ):
                    print(f"  {DIM_WHITE}OpenCode aberto. Faça login novamente.{RESET}\n")
                    if self.config.get('auto_rotate', True):
                        self.monitor.start()
                else:
                    print(f"  {DIM_WHITE}Abra o OpenCode manualmente pelo menu.{RESET}\n")
            else:
                print(f"\n  {DIM_WHITE}ERRO - Verifique os logs em ~/.opencode-infinity-simple/logs/{RESET}\n")
        else:
            print(f"\n  {DIM_WHITE}Operacao cancelada{RESET}\n")
        
        print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        read_key(blocking=True)
        self.update_menu_options()
    
    def show_help(self):
        self.clear_screen()
        print(f"\n  {BOLD_RED}{self.t('help_title')}{RESET}")
        print(f"  {DIM_WHITE}{'─' * 65}{RESET}\n")
        
        if self.lang == 'pt':
            print(f"  {RED}1. INICIAR / PARAR OPENCODE:{RESET}")
            print(f"     {WHITE}Inicia o OpenCode já conectado ao WARP e com o monitor ativo.{RESET}")
            print(f"     {DIM_WHITE}Quando o OpenCode atinge o limite de uso, ele troca de IP{RESET}")
            print(f"     {DIM_WHITE}automaticamente sem você precisar fazer nada.{RESET}\n")
            
            print(f"  {RED}2. ROTACIONAR IP:{RESET}")
            print(f"     {WHITE}Troca o seu IP pelo Cloudflare WARP na hora (~15 segundos).{RESET}")
            print(f"     {DIM_WHITE}Útil quando o OpenCode travar ou quando você quiser um novo IP{RESET}")
            print(f"     {DIM_WHITE}imediatamente sem deslogar da sua conta.{RESET}\n")
            
            print(f"  {RED}3. RESET PROFUNDO:{RESET}")
            print(f"     {WHITE}O botão de emergência quando a cota da conta estiver esgotada.{RESET}")
            print(f"     {DIM_WHITE}• Arquiva seus chats em: Desktop\\opencode_chats_archiviate{RESET}")
            print(f"     {DIM_WHITE}• Limpa tokens antigos e cache do OpenCode{RESET}")
            print(f"     {DIM_WHITE}• Gera novo IP. No próximo login, o contador começa do zero!{RESET}\n")
            
            print(f"  {RED}4. TECLAS DE CONTROLE:{RESET}")
            print(f"     {WHITE}W{RESET} ou {WHITE}↑{RESET}   : Subir no menu")
            print(f"     {WHITE}S{RESET} ou {WHITE}↓{RESET}   : Descer no menu")
            print(f"     {WHITE}ENTER{RESET}   : Selecionar opção")
            print(f"     {WHITE}ESC{RESET}     : Sair do aplicativo\n")
            
            print(f"  {RED}5. REQUISITOS (CLOUDFLARE WARP & PROXY):{RESET}")
            print(f"     {WHITE}• Precisa do Cloudflare WARP instalado: {RED}https://1.1.1.1/{RESET}")
            if os.name == 'nt':
                print(f"     {BOLD_RED}• OBRIGATÓRIO:{RESET} {WHITE}Abra o Cloudflare WARP e ligue-o antes de usar o script!{RESET}")
            else:
                print(f"     {BOLD_RED}• OBRIGATÓRIO:{RESET} {WHITE}O serviço WARP e o comando warp-cli precisam estar instalados e ativos.{RESET}")
            print(f"     {WHITE}• NÃO é necessário configurar proxy ou porta 40000 manualmente:{RESET}")
            print(f"     {DIM_WHITE}  O CodeOpen configura o modo proxy e a porta 40000 de forma{RESET}")
            print(f"     {DIM_WHITE}  100% automática através do comando warp-cli.{RESET}\n")
        else:
            print(f"  {RED}1. START / STOP OPENCODE:{RESET}")
            print(f"     {WHITE}Starts OpenCode routed through WARP with automatic log monitoring.{RESET}")
            print(f"     {DIM_WHITE}When OpenCode hits usage limits, it automatically rotates IP{RESET}")
            print(f"     {DIM_WHITE}and resumes without manual intervention.{RESET}\n")
            
            print(f"  {RED}2. ROTATE IP:{RESET}")
            print(f"     {WHITE}Instantly changes your IP via Cloudflare WARP (~15 seconds).{RESET}")
            print(f"     {DIM_WHITE}Use when OpenCode hits a rate limit and you want a fresh IP{RESET}")
            print(f"     {DIM_WHITE}without signing out.{RESET}\n")
            
            print(f"  {RED}3. DEEP RESET:{RESET}")
            print(f"     {WHITE}Emergency reset when your account quota is completely exhausted.{RESET}")
            print(f"     {DIM_WHITE}• Archives your chats to: Desktop\\opencode_chats_archiviate{RESET}")
            print(f"     {DIM_WHITE}• Wipes old tokens and local cache{RESET}")
            print(f"     {DIM_WHITE}• Generates fresh IP. On next sign-in, usage quota resets!{RESET}\n")
            
            print(f"  {RED}4. CONTROL KEYS:{RESET}")
            print(f"     {WHITE}W{RESET} or {WHITE}↑{RESET}   : Move up")
            print(f"     {WHITE}S{RESET} or {WHITE}↓{RESET}   : Move down")
            print(f"     {WHITE}ENTER{RESET}   : Select option")
            print(f"     {WHITE}ESC{RESET}     : Exit application\n")
            
            print(f"  {RED}5. REQUIREMENTS (WARP & PROXY PORT 40000):{RESET}")
            print(f"     {WHITE}• Requires Cloudflare WARP installed: {RED}https://1.1.1.1/{RESET}")
            if os.name == 'nt':
                print(f"     {BOLD_RED}• MANDATORY:{RESET} {WHITE}Open Cloudflare WARP and connect it before starting!{RESET}")
            else:
                print(f"     {BOLD_RED}• REQUIRED:{RESET} {WHITE}Cloudflare WARP and warp-cli must be installed and running.{RESET}")
            print(f"     {WHITE}• NO manual proxy or port configuration is needed:{RESET}")
            print(f"     {DIM_WHITE}  CodeOpen configures proxy mode on local port 40000 100%{RESET}")
            print(f"     {DIM_WHITE}  automatically through warp-cli commands.{RESET}\n")
            
        print(f"  {DIM_WHITE}{'─' * 65}{RESET}")
        print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        read_key(blocking=True)
        self.update_menu_options()
    
    def print_doctor(self):
        """Diagnóstico somente leitura: não inicia, rotaciona nem apaga nada."""
        self.clear_screen()
        print(f"{RED}{LOGO}{RESET}")
        print(f"  {BOLD_RED}DIAGNOSTICO{RESET} {DIM_WHITE}(doctor - somente leitura){RESET}")
        print(f"  {DIM_WHITE}{'─' * 62}{RESET}\n")

        def mark(value):
            return f"{GREEN}OK{RESET}" if value else f"{BOLD_RED}FALTA{RESET}"

        config_file = self.config.config_file
        print(f"  Python        : {sys.version.split()[0]}  ({sys.platform})")
        print(f"  Diretorio     : {os.getcwd()}")
        print(f"  Config        : {mark(config_file.exists())} {config_file}")
        print(f"  Idioma        : {self.lang}")
        print(
            f"  Metodo        : {self.config.get('connection_method', 'WARP')}"
            f"   auto_rotate={self.config.get('auto_rotate', True)}"
            f"   hunt_max={self.config.get('hunt_max')}"
        )

        logs_dir = Path.home() / ".opencode-infinity-simple" / "logs"
        logs = sorted(logs_dir.glob("*.log")) if logs_dir.exists() else []
        print(f"  Logs          : {mark(logs_dir.exists())} {len(logs)} arquivo(s) em {logs_dir}")

        warp_ok = self.connection.check_warp_installed()
        print(f"  WARP          : {mark(warp_ok)} {self.connection.warp_cli}")
        if warp_ok:
            status = self.connection.warp_call(['status'], timeout=8)
            text = (status.stdout or '') + (status.stderr or '')
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            print(f"  WARP status   : {lines[-1] if lines else 'sem resposta'}")
            direct_ip = self.connection.get_current_ip(use_proxy=False)
            print(f"  IP direto     : {direct_ip or 'indisponivel'}")

        opencode_path = self.opencode.find_opencode()
        print(f"  OpenCode      : {mark(opencode_path)} {opencode_path or 'nao encontrado'}")
        if opencode_path:
            tui = self.opencode.find_running_pid()
            service = self.opencode.find_service_pid()
            print(f"  TUI           : {f'rodando (PID {tui})' if tui else 'parado'}"
                  f"   servico: {f'rodando (PID {service})' if service else 'parado'}")

        session_id, model, folder = self.opencode.latest_session()
        print(f"  Sessao recente: {session_id or 'nenhuma'}   modelo: {model or 'padrao'}")
        if folder:
            print(f"                  pasta: {folder}")

        data = self.opencode.get_data_folder()
        auth = self.opencode.get_auth_file()
        creds = self.opencode.get_credential_count()
        print(f"  Dados         : {mark(data.exists())} {data}")
        if creds is None:
            print(f"  Credenciais   : {DIM_WHITE}nao verificavel (sem opencode.db){RESET}")
        else:
            print(f"  Credenciais   : {mark(creds > 0)} {creds} em opencode.db")
        print(f"  auth.json     : {DIM_WHITE}legado ({'presente' if auth.exists() else 'ausente'}){RESET}"
              f" {DIM_WHITE}- o reset apaga as credenciais junto com o banco{RESET}")

        print()
        print(f"  {DIM_WHITE}{'─' * 62}{RESET}")
        print(f"  {DIM_WHITE}Nada foi iniciado ou alterado. Log detalhado em {logs_dir}{RESET}\n")

    def exit_app(self):
        self.clear_screen()
        print(f"\n\n  {BOLD_RED}CodeOpen{RESET}")
        print(f"  {DIM_WHITE}by OFICINA-DO-BERG{RESET}\n")
        print(f"  {DIM_WHITE}Encerrando...{RESET}\n")
        
        if self.orchestrator.get_status()['monitoring']:
            self.orchestrator.stop_flow()
        if self.orchestrator.get_status()['opencode_running']:
            self.opencode.stop()


def parse_args(argv):
    """`python cli.py [pt|en] [--doctor] [--help]`"""
    lang = None
    doctor = False
    for arg in argv:
        low = arg.lower()
        if low in ('--doctor', '-d'):
            doctor = True
        elif low in ('--help', '-h'):
            print("\n  CodeOpen CLI\n")
            print("  uso: python cli.py [pt|en] [--doctor]\n")
            print("    --doctor   diagnostico somente leitura (nao inicia nada)\n")
            raise SystemExit(0)
        elif low in TRANSLATIONS:
            lang = low
    return lang, doctor


if __name__ == "__main__":
    lang, doctor = parse_args(sys.argv[1:])

    if not lang:
        # lembra a última escolha do seletor de idioma (.language)
        try:
            lang = Path(__file__).with_name('.language').read_text(encoding='utf-8').strip()
        except OSError:
            lang = 'pt'

    cli = CodeOpenCLI(lang=lang)

    try:
        if doctor:
            cli.print_doctor()
        else:
            with raw_terminal():
                cli.main_menu()
    except KeyboardInterrupt:
        cli.exit_app()
