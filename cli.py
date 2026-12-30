# -*- coding: utf-8 -*-
"""
CodeOpen - Interface CLI
by OFICINA-DO-BERG
"""

import os
import sys
import time
import io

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
from utils.terminal import KeyReader, clear_screen as clear_terminal, use_ansi, wait_key, ask_confirm

logger = get_logger(__name__)

# Detectar suporte ANSI
USE_ANSI = use_ansi()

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
        self.lang = lang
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
        clear_terminal()
    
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
    
    @staticmethod
    def get_key(keys):
        """Traduz a tecla lida pelo KeyReader para a navegação do menu."""
        key = keys.get_key(timeout=0.05)
        if key is None:
            return None
        if key == 'enter':
            return 'enter'
        if key == 'esc':
            return 'esc'
        if key in ('up', 'w', 'W'):
            return 'up'
        if key in ('down', 's', 'S'):
            return 'down'
        return None

    def main_menu(self):
        last_option = -1
        last_state = None

        with KeyReader() as keys:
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

                key = self.get_key(keys)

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
            print(f"\n  {WHITE}Iniciando OpenCode com monitoramento automático...{RESET}\n")
            success = self.orchestrator.start_full_flow()
            if success:
                print(f"  {RED}OK - OpenCode iniciado com sucesso!{RESET}")
                print(f"  {DIM_WHITE}Modo automático ativo: ao atingir limites o CodeOpen troca de rota/modelo sozinho.{RESET}\n")
            else:
                if not self.opencode.find_opencode():
                    print(f"  {RED}ERRO: OpenCode não foi encontrado!{RESET}")
                    print(f"  {WHITE}Instale o OpenCode CLI e garanta que 'opencode' está no PATH.{RESET}\n")
                elif (self.config.get('connection_method') or 'AUTO').upper() == 'WARP' \
                        and not self.connection.check_warp_installed() \
                        and not self.config.get('allow_direct_fallback', True):
                    print(f"  {RED}ERRO: Cloudflare WARP não foi encontrado!{RESET}")
                    print(f"  {WHITE}Instale em: {RED}https://1.1.1.1/{RESET} ou use connection_method=DIRECT no config.{RESET}\n")
                else:
                    print(f"  {RED}ERRO: Falha ao iniciar o OpenCode.{RESET}")
                    print(f"  {DIM_WHITE}Verifique os logs em ~/.opencode-infinity-simple/logs/{RESET}\n")

        print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        wait_key()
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

        print(f"\n  {WHITE}Iniciando CONVERSA NOVA...{RESET}\n")
        success = self.orchestrator.start_full_flow(fresh=True)
        if success:
            print(f"  {RED}OK - Conversa nova aberta!{RESET}")
            print(f"  {DIM_WHITE}A conversa antiga continua guardada: use INICIAR OPENCODE para voltar a ela.{RESET}\n")
        else:
            print(f"  {RED}ERRO: Falha ao abrir a conversa nova.{RESET}")
            print(f"  {DIM_WHITE}Verifique os logs em ~/.opencode-infinity-simple/logs/{RESET}\n")

        print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        wait_key()
        self.update_menu_options()

    def rotate_ip(self):
        if getattr(self.orchestrator, 'is_unlocking', False):
            self.clear_screen()
            print(f"\n  {YELLOW}Aguarde: Um desbloqueio e rotação de IP já estão em andamento!{RESET}\n")
            time.sleep(2)
            self.update_menu_options()
            return

        self.clear_screen()
        if not self.connection.check_warp_installed():
            print(f"\n  {YELLOW}Cloudflare WARP (warp-cli) não está instalado neste sistema.{RESET}")
            print(f"  {DIM_WHITE}No Linux, instale o cliente WARP (https://developers.cloudflare.com/warp-client/) para trocar o IP.{RESET}")
            print(f"  {DIM_WHITE}Sem WARP o CodeOpen usa conexão direta e fallback de modelos livres nos limites.{RESET}\n")
            print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
            wait_key()
            self.update_menu_options()
            return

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
        wait_key()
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
        archive_root = self.opencode.get_archive_root()
        backup_root = self.opencode.get_backup_root()
        print(f"  {WHITE}O que vai acontecer (Padrão Original C++):{RESET}\n")
        print(f"  {WHITE}1. Parar OpenCode (se estiver rodando){RESET}")
        print(f"  {WHITE}2. Arquivar bancos de dados e storage em {archive_root}{RESET}")
        print(f"  {WHITE}3. Fazer backup e deletar tokens de autenticação{RESET}")
        print(f"  {WHITE}4. Remover snapshots DPAPI (Windows; impede restauração de sessão){RESET}")
        print(f"  {WHITE}5. Limpar pasta de cache ({self.opencode.get_cache_folder()}){RESET}")
        print(f"  {WHITE}6. Rotacionar IP e renovar registro via WARP (se instalado){RESET}\n")
        print(f"  {RED}IMPORTANTE:{RESET}")
        print(f"  {DIM_WHITE}- Seus chats ficam salvos em: {archive_root}/<timestamp>{RESET}")
        print(f"  {DIM_WHITE}- Backup dos tokens em: {backup_root}/<timestamp>{RESET}")
        print(f"  {DIM_WHITE}- Você precisará fazer login novamente no OpenCode{RESET}\n")
        print(f"  {RED}Confirmar? (S/N ou Y/N):{RESET} ", end='', flush=True)

        confirmed = ask_confirm()
        print()

        if confirmed:
            print(f"\n  {WHITE}Executando deep reset completo...{RESET}\n")
            self.monitor.stop()
            if self.opencode.is_running():
                self.opencode.stop()
            self.opencode.stop_service()

            success = self.rotator.rotate(deep_reset=True)
            if success:
                print(f"\n  {RED}SUCESSO!{RESET}")
                print(f"  {WHITE}Chats arquivados em: {archive_root}{RESET}")
                if self.connection.check_warp_installed():
                    print(f"  {WHITE}Cache limpo e novo registro WARP ativo com IP novo.{RESET}\n")
                else:
                    print(f"  {WHITE}Cache limpo. Sem WARP: o IP não foi trocado.{RESET}\n")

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
        wait_key()
        self.update_menu_options()
    
    def show_help(self):
        self.clear_screen()
        print(f"\n  {BOLD_RED}AJUDA - COMO USAR O CODEOPEN{RESET}")
        print(f"  {DIM_WHITE}{'─' * 65}{RESET}\n")
        
        if self.lang == 'pt':
            print(f"  {RED}1. INICIAR / PARAR OPENCODE:{RESET}")
            print(f"     {WHITE}Inicia o OpenCode com o monitor de logs ativo.{RESET}")
            print(f"     {DIM_WHITE}Ao atingir o limite, o CodeOpen tenta nova rota (WARP) e/ou{RESET}")
            print(f"     {DIM_WHITE}troca para outro modelo livre automaticamente.{RESET}\n")
            
            print(f"  {RED}2. ROTACIONAR IP:{RESET}")
            print(f"     {WHITE}Troca o seu IP pelo Cloudflare WARP na hora (~15 segundos).{RESET}")
            print(f"     {DIM_WHITE}Útil quando o OpenCode travar ou quando você quiser um novo IP{RESET}")
            print(f"     {DIM_WHITE}imediatamente sem deslogar da sua conta.{RESET}\n")
            
            print(f"  {RED}3. RESET PROFUNDO:{RESET}")
            print(f"     {WHITE}O botão de emergência quando a cota da conta estiver esgotada.{RESET}")
            print(f"     {DIM_WHITE}• Arquiva seus chats em: {self.opencode.get_archive_root()}{RESET}")
            print(f"     {DIM_WHITE}• Limpa tokens antigos e cache do OpenCode{RESET}")
            print(f"     {DIM_WHITE}• Gera novo IP. No próximo login, o contador começa do zero!{RESET}\n")
            
            print(f"  {RED}4. TECLAS DE CONTROLE:{RESET}")
            print(f"     {WHITE}W{RESET} ou {WHITE}↑{RESET}   : Subir no menu")
            print(f"     {WHITE}S{RESET} ou {WHITE}↓{RESET}   : Descer no menu")
            print(f"     {WHITE}ENTER{RESET}   : Selecionar opção")
            print(f"     {WHITE}ESC{RESET}     : Sair do aplicativo\n")
            
            print(f"  {RED}5. REQUISITOS (WARP OPCIONAL):{RESET}")
            print(f"     {WHITE}• Cloudflare WARP é opcional: {RED}https://1.1.1.1/{RESET}")
            print(f"     {DIM_WHITE}• Com WARP (warp-cli): o CodeOpen configura proxy na porta 40000{RESET}")
            print(f"     {DIM_WHITE}  e rotaciona o IP quando aparece limite de uso.{RESET}")
            print(f"     {DIM_WHITE}• Sem WARP: conexão direta + fallback de modelos livres.{RESET}\n")
        else:
            print(f"  {RED}1. START / STOP OPENCODE:{RESET}")
            print(f"     {WHITE}Starts OpenCode with automatic log monitoring.{RESET}")
            print(f"     {DIM_WHITE}When OpenCode hits usage limits, it tries a new route (WARP) and/or{RESET}")
            print(f"     {DIM_WHITE}switches to another free model automatically.{RESET}\n")
            
            print(f"  {RED}2. ROTATE IP:{RESET}")
            print(f"     {WHITE}Instantly changes your IP via Cloudflare WARP (~15 seconds).{RESET}")
            print(f"     {DIM_WHITE}Use when OpenCode hits a rate limit and you want a fresh IP{RESET}")
            print(f"     {DIM_WHITE}without signing out.{RESET}\n")
            
            print(f"  {RED}3. DEEP RESET:{RESET}")
            print(f"     {WHITE}Emergency reset when your account quota is completely exhausted.{RESET}")
            print(f"     {DIM_WHITE}• Archives your chats to: {self.opencode.get_archive_root()}{RESET}")
            print(f"     {DIM_WHITE}• Wipes old tokens and local cache{RESET}")
            print(f"     {DIM_WHITE}• Generates fresh IP. On next sign-in, usage quota resets!{RESET}\n")
            
            print(f"  {RED}4. CONTROL KEYS:{RESET}")
            print(f"     {WHITE}W{RESET} or {WHITE}↑{RESET}   : Move up")
            print(f"     {WHITE}S{RESET} or {WHITE}↓{RESET}   : Move down")
            print(f"     {WHITE}ENTER{RESET}   : Select option")
            print(f"     {WHITE}ESC{RESET}     : Exit application\n")
            
            print(f"  {RED}5. REQUIREMENTS (WARP OPTIONAL):{RESET}")
            print(f"     {WHITE}• Cloudflare WARP is optional: {RED}https://1.1.1.1/{RESET}")
            print(f"     {DIM_WHITE}• With WARP (warp-cli): CodeOpen configures proxy on port 40000{RESET}")
            print(f"     {DIM_WHITE}  and rotates the IP when a usage limit appears.{RESET}")
            print(f"     {DIM_WHITE}• Without WARP: direct connection + free-model fallback.{RESET}\n")
            
        print(f"  {DIM_WHITE}{'─' * 65}{RESET}")
        print(f"  {DIM_WHITE}{self.t('press_key')}...{RESET}")
        wait_key()
        self.update_menu_options()
    
    def exit_app(self):
        self.clear_screen()
        print(f"\n\n  {BOLD_RED}CodeOpen{RESET}")
        print(f"  {DIM_WHITE}by OFICINA-DO-BERG{RESET}\n")
        print(f"  {DIM_WHITE}Encerrando...{RESET}\n")
        
        if self.orchestrator.get_status()['monitoring']:
            self.orchestrator.stop_flow()
        if self.orchestrator.get_status()['opencode_running']:
            self.opencode.stop()


if __name__ == "__main__":
    lang = 'pt'
    if len(sys.argv) > 1:
        lang = sys.argv[1]
    
    cli = CodeOpenCLI(lang=lang)
    
    try:
        cli.main_menu()
    except KeyboardInterrupt:
        cli.exit_app()
