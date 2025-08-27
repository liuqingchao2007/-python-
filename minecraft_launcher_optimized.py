import sys
import os
import json
import subprocess
import requests
import platform
import shutil
import webbrowser
import warnings
from datetime import datetime
from PyQt5.QtWidgets import (QApplication, QMainWindow, QTabWidget, QListWidget, 
                            QListWidgetItem, QPushButton, QVBoxLayout, QHBoxLayout, 
                            QWidget, QLabel, QMessageBox, QGroupBox, QFileDialog, 
                            QProgressBar, QComboBox, QLineEdit, QCheckBox, QFrame,
                            QTextEdit, QSplitter, QMenu, QAction, QInputDialog,
                            QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem,
                            QSystemTrayIcon, QGridLayout, QHeaderView)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer, QPoint
from PyQt5.QtGui import QFont, QIcon, QColor
import glob  

# 替换所有 shutil.glob 为 glob.glob
files = glob.glob("*.txt")

# 如果你的代码中确实需要使用shutil模块的其他功能
import shutil
# 例如使用shutil的复制功能
# shutil.copy("source.txt", "destination.txt")

# 如果你无法修改源代码，作为临时解决方法，可以在程序入口处添加：
import shutil
import glob

# 为shutil模块添加glob属性，指向glob.glob
if not hasattr(shutil, 'glob'):
    shutil.glob = glob.glob

# 假设需要检查安装的依赖，这里以 requests 为例（你实际按需替换）
REQUIRED_DEPENDENCIES = ["requests"]  

def check_dependencies():
    missing = []
    for dep in REQUIRED_DEPENDENCIES:
        try:
            __import__(dep)
        except ImportError:
            missing.append(dep)
    return missing

def install_dependencies(deps):
    try:
        # 使用 pip 安装，这里假设系统环境里 pip 可直接调用，若有虚拟环境需调整
        subprocess.check_call([sys.executable, "-m", "pip", "install", *deps])
        return True
    except subprocess.CalledProcessError as e:
        print(f"安装依赖失败: {e}")
        return False

def show_dependency_dialog():
    app = QApplication(sys.argv) if not QApplication.instance() else QApplication.instance()
    
    missing_deps = check_dependencies()
    if not missing_deps:
        QMessageBox.information(None, "依赖检查", "所有依赖已安装")
        return
    
    dialog = QDialog()
    dialog.setWindowTitle("依赖缺失")
    layout = QVBoxLayout(dialog)
    
    info_label = QLabel(f"以下依赖缺失：{', '.join(missing_deps)}\n选择操作：")
    layout.addWidget(info_label)
    
    radio_check = QRadioButton("1. 检查依赖是否安装（手动确认）")
    radio_install = QRadioButton("2. 自动安装依赖")
    radio_install.setChecked(True)  # 默认选自动安装
    layout.addWidget(radio_check)
    layout.addWidget(radio_install)
    
    confirm_btn = QPushButton("确认")
    confirm_btn.clicked.connect(lambda: handle_choice(dialog, radio_install.isChecked(), missing_deps))
    layout.addWidget(confirm_btn)
    
    dialog.exec_()

def handle_choice(dialog, install, deps):
    if install:
        success = install_dependencies(deps)
        if success:
            QMessageBox.information(None, "安装成功", "依赖安装完成")
        else:
            QMessageBox.critical(None, "安装失败", "依赖安装出错，请手动检查")
    else:
        # 这里可打开终端或显示指引让用户手动检查，简单示例就提示
        QMessageBox.information(None, "手动检查", "请手动确认依赖是否安装，可通过 pip list 等命令查看")
    dialog.accept()

if __name__ == "__main__":
    show_dependency_dialog()
# 忽略弃用警告
warnings.filterwarnings("ignore", category=DeprecationWarning)

# 版本信息类 - 存储版本相关信息
class VersionInfo:
    def __init__(self, version_id, version_type, release_time, url):
        self.version_id = version_id
        self.version_type = version_type
        self.release_time = release_time
        self.url = url
        
    def to_dict(self):
        return {
            "version_id": self.version_id,
            "version_type": self.version_type,
            "release_time": self.release_time,
            "url": self.url
        }

# 下载线程基类
class DownloadThread(QThread):
    progress_updated = pyqtSignal(int)
    download_finished = pyqtSignal(bool, str, str)  # 成功标志、消息、路径
    download_canceled = pyqtSignal()

    def __init__(self, save_dir):
        super().__init__()
        self.save_dir = save_dir
        self.is_canceled = False
        self.save_path = ""

    def cancel_download(self):
        self.is_canceled = True

    def _download_file(self, url):
        """通用文件下载方法"""
        try:
            os.makedirs(self.save_dir, exist_ok=True)
            
            # 支持断点续传
            headers = {}
            downloaded_size = 0
            if os.path.exists(self.save_path):
                downloaded_size = os.path.getsize(self.save_path)
                headers["Range"] = f"bytes={downloaded_size}-"

            response = requests.get(url, stream=True, timeout=15, headers=headers)
            response.raise_for_status()

            # 获取总文件大小
            total_size = int(response.headers.get("content-length", 0))
            if total_size == 0:
                raise Exception("无法获取文件大小，下载链接可能已失效")
            total_size += downloaded_size

            # 写入文件
            with open(self.save_path, "ab") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if self.is_canceled:
                        self._cleanup_incomplete_file()
                        self.download_canceled.emit()
                        return False
                    if chunk:
                        f.write(chunk)
                        downloaded_size += len(chunk)
                        progress = int((downloaded_size / total_size) * 100)
                        self.progress_updated.emit(progress)

            if os.path.getsize(self.save_path) < total_size:
                self._cleanup_incomplete_file()
                raise Exception("下载文件不完整，可能是网络中断")

            return True
            
        except Exception as e:
            self._cleanup_incomplete_file()
            self.download_finished.emit(False, f"下载失败：{str(e)}", "")
            return False

    def _cleanup_incomplete_file(self):
        """清理不完整的下载文件"""
        if os.path.exists(self.save_path) and self.is_canceled:
            try:
                os.remove(self.save_path)
            except:
                pass

# Java下载线程
class JavaDownloadThread(DownloadThread):
    def __init__(self, save_dir):
        super().__init__(save_dir)
        self.download_url = self.get_java_download_url()
        self.installer_name = self.get_installer_name()
        self.save_path = os.path.join(save_dir, self.installer_name)

    def get_java_download_url(self):
        """根据系统获取Adoptium OpenJDK下载链接"""
        sys_type = platform.system()
        arch = platform.machine()

        # 适配64位系统
        if arch.endswith("64") or arch in ["x86_64", "amd64"]:
            arch = "x64"
        else:
            raise Exception("不支持32位系统，请手动安装Java")

        # Adoptium OpenJDK 17 LTS 下载链接
        if sys_type == "Windows":
            return "https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.9%2B9/OpenJDK17U-jre_x64_windows_hotspot_17.0.9_9.msi"
        elif sys_type == "Darwin":  # macOS
            return "https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.9%2B9/OpenJDK17U-jre_x64_mac_hotspot_17.0.9_9.dmg"
        elif sys_type == "Linux":
            if platform.dist()[0] in ["Ubuntu", "Debian"]:
                return "https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.9%2B9/OpenJDK17U-jre_x64_linux_hotspot_17.0.9_9.deb"
            else:  # CentOS/RHEL
                return "https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.9%2B9/OpenJDK17U-jre_x64_linux_hotspot_17.0.9_9.rpm"
        else:
            raise Exception(f"不支持{sys_type}系统，请手动安装Java")

    def get_installer_name(self):
        """根据系统获取安装包文件名"""
        sys_type = platform.system()
        if sys_type == "Windows":
            return "OpenJDK17-JRE-Windows-x64.msi"
        elif sys_type == "Darwin":
            return "OpenJDK17-JRE-macOS-x64.dmg"
        elif sys_type == "Linux":
            if platform.dist()[0] in ["Ubuntu", "Debian"]:
                return "OpenJDK17-JRE-Linux-x64.deb"
            else:
                return "OpenJDK17-JRE-Linux-x64.rpm"
        else:
            return "OpenJDK17-JRE-Installer"

    def run(self):
        try:
            self.progress_updated.emit(0)
            
            # 执行下载
            success = self._download_file(self.download_url)
            
            if success and not self.is_canceled:
                self.download_finished.emit(True, "Java安装包下载完成", self.save_path)
                
        except Exception as e:
            self.download_finished.emit(False, f"下载失败：{str(e)}", "")

# 版本下载线程
class VersionDownloader(DownloadThread):
    def __init__(self, minecraft_dir, version_info):
        super().__init__(os.path.join(minecraft_dir, "versions"))
        self.minecraft_dir = minecraft_dir
        self.version_info = version_info
        self.temp_dir = os.path.join(os.path.expanduser("~"), ".minecraft_pcl2", "temp")
        os.makedirs(self.temp_dir, exist_ok=True)
        self.version_id = version_info.version_id
        self.version_dir = os.path.join(self.minecraft_dir, "versions", self.version_id)
    
    def run(self):
        try:
            self.progress_updated.emit(10)
            
            # 检查版本是否已存在
            if os.path.exists(self.version_dir):
                self.download_finished.emit(True, f"版本 {self.version_id} 已安装", self.version_dir)
                return

            # 下载版本详细信息
            try:
                version_response = requests.get(self.version_info.url, timeout=10)
                version_response.raise_for_status()
                self.version_data = version_response.json()
            except requests.exceptions.RequestException as e:
                raise Exception(f"获取版本 {self.version_id} 详情失败: {str(e)}")
            
            # 创建版本目录
            self.progress_updated.emit(20)
            os.makedirs(self.version_dir, exist_ok=True)
            json_path = os.path.join(self.version_dir, f"{self.version_id}.json")
            jar_path = os.path.join(self.version_dir, f"{self.version_id}.jar")
            
            # 保存版本JSON文件
            self.progress_updated.emit(30)
            with open(json_path, 'w', encoding='utf-8') as f:
                json.dump(self.version_data, f, indent=2)
            
            # 下载客户端JAR
            self.progress_updated.emit(40)
            client_download = self.version_data.get("downloads", {}).get("client")
            if not client_download:
                raise Exception(f"版本 {self.version_id} 无客户端下载链接")
            
            # 设置JAR文件保存路径
            self.save_path = jar_path
            success = self._download_file(client_download["url"])
            
            if not success or self.is_canceled:
                return
            
            # 下载资源索引
            self.progress_updated.emit(90)
            self.download_assets()
            
            self.progress_updated.emit(100)
            self.download_finished.emit(True, f"版本 {self.version_id} 下载完成", self.version_dir)
        except Exception as e:
            self.download_finished.emit(False, str(e), "")
    
    def download_assets(self):
        """下载版本所需资源文件"""
        assets_dir = os.path.join(self.minecraft_dir, "assets")
        os.makedirs(assets_dir, exist_ok=True)
        
        assets_index = self.version_data.get("assetIndex")
        if not assets_index:
            return
        
        index_path = os.path.join(assets_dir, "indexes", f"{assets_index['id']}.json")
        os.makedirs(os.path.dirname(index_path), exist_ok=True)
        try:
            index_response = requests.get(assets_index["url"], timeout=10)
            with open(index_path, 'w', encoding='utf-8') as f:
                json.dump(index_response.json(), f, indent=2)
        except:
            print("资源索引下载失败，可能影响游戏启动")

# 模组加载器安装线程基类
class ModLoaderInstaller(QThread):
    progress_updated = pyqtSignal(int)
    install_finished = pyqtSignal(bool, str)
    
    def __init__(self, minecraft_dir, mc_version, loader_version, java_path):
        super().__init__()
        self.minecraft_dir = minecraft_dir
        self.mc_version = mc_version
        self.loader_version = loader_version
        self.java_path = java_path
        self.temp_dir = os.path.join(os.path.expanduser("~"), ".minecraft_pcl2", "temp")
        os.makedirs(self.temp_dir, exist_ok=True)
        self.installer_path = ""

    def run(self):
        try:
            self.progress_updated.emit(10)
            
            # 检查Java路径
            if not os.path.exists(self.java_path):
                raise Exception(f"Java路径不存在: {self.java_path}")

            # 下载安装包
            if not self.download_installer():
                return

            # 运行安装程序
            self.progress_updated.emit(75)
            if not self.run_installer():
                raise Exception("安装程序执行失败")

            # 清理临时文件
            self.cleanup()

            self.progress_updated.emit(100)
            self.install_finished.emit(True, f"{self.get_loader_name()} {self.loader_version} 安装成功")
            
        except Exception as e:
            self.install_finished.emit(False, str(e))

    def download_installer(self):
        """下载安装包"""
        try:
            response = requests.get(self.get_download_url(), stream=True, timeout=10)
            response.raise_for_status()
            
            with open(self.installer_path, 'wb') as f:
                total_size = int(response.headers.get('content-length', 0))
                downloaded = 0
                for data in response.iter_content(chunk_size=4096):
                    if data:
                        f.write(data)
                        downloaded += len(data)
                        if total_size > 0:
                            progress = 10 + int((downloaded / total_size) * 60)
                            self.progress_updated.emit(progress)
            
            return os.path.exists(self.installer_path) and os.path.getsize(self.installer_path) > 0
        except Exception as e:
            raise Exception(f"{self.get_loader_name()}安装包下载失败: {str(e)}")

    def cleanup(self):
        """清理临时文件"""
        if os.path.exists(self.installer_path):
            try:
                os.remove(self.installer_path)
            except Exception as e:
                print(f"临时文件清理失败: {str(e)}")

    # 子类需要实现的方法
    def get_loader_name(self):
        raise NotImplementedError()
        
    def get_download_url(self):
        raise NotImplementedError()
        
    def run_installer(self):
        raise NotImplementedError()

# Forge安装线程
class ForgeInstaller(ModLoaderInstaller):
    def get_loader_name(self):
        return "Forge"
        
    def get_download_url(self):
        self.installer_path = os.path.join(self.temp_dir, f"forge-{self.mc_version}-{self.loader_version}-installer.jar")
        return f"https://files.minecraftforge.net/maven/net/minecraftforge/forge/{self.mc_version}-{self.loader_version}/forge-{self.mc_version}-{self.loader_version}-installer.jar"
        
    def run_installer(self):
        cmd = [
            self.java_path, "-jar", self.installer_path,
            "--installClient",
            "--dir", self.minecraft_dir
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        return result.returncode == 0 and "Successfully installed client" in result.stdout

# Fabric安装线程
class FabricInstaller(ModLoaderInstaller):
    def get_loader_name(self):
        return "Fabric"
        
    def get_download_url(self):
        self.installer_path = os.path.join(self.temp_dir, f"fabric-installer-{self.loader_version}.jar")
        return f"https://maven.fabricmc.net/net/fabricmc/fabric-installer/{self.loader_version}/fabric-installer-{self.loader_version}.jar"
        
    def run_installer(self):
        cmd = [
            self.java_path, "-jar", self.installer_path,
            "client",
            "-dir", self.minecraft_dir,
            "-mcversion", self.mc_version
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        return result.returncode == 0

# 启动器主类
class PCL2StyleLauncher(QMainWindow):
    # 全局样式表 - 采用PCL2风格的蓝色主题
    GLOBAL_STYLE = """
    QMainWindow {
        background-color: #f5f7fa;
    }

    QTabWidget::pane {
        border: 1px solid #d0d7dc;
        border-radius: 6px;
        background-color: white;
    }

    QTabBar::tab {
        background-color: #f5f7fa;
        color: #333;
        padding: 8px 16px;
        border: none;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        font-size: 10pt;
        margin-right: 2px;
    }

    QTabBar::tab:selected {
        background-color: white;
        color: #2d7ff9;
        font-weight: 500;
        border: 1px solid #d0d7dc;
        border-bottom-color: white;
    }

    QPushButton {
        background-color: #2d7ff9;
        color: white;
        border: none;
        border-radius: 4px;
        padding: 6px 12px;
        font-size: 9pt;
    }

    QPushButton:hover {
        background-color: #256fe3;
    }

    QPushButton:pressed {
        background-color: #1e5fce;
    }

    QPushButton:disabled {
        background-color: #c9cdD2;
    }

    QPushButton#SecondaryBtn {
        background-color: #f0f2f5;
        color: #333;
    }

    QPushButton#SecondaryBtn:hover {
        background-color: #e5e8ed;
    }

    QPushButton#DangerBtn {
        background-color: #e74c3c;
    }

    QPushButton#DangerBtn:hover {
        background-color: #c0392b;
    }

    QListWidget, QTreeWidget, QTableWidget {
        border: 1px solid #d0d7dc;
        border-radius: 4px;
        padding: 5px;
        background-color: white;
    }

    QListWidget::item, QTreeWidget::item {
        padding: 6px;
        border-bottom: 1px solid #f0f2f5;
    }

    QListWidget::item:selected, QTreeWidget::item:selected {
        background-color: #e8f0fe;
        color: #2d7ff9;
        border-radius: 2px;
    }

    QGroupBox {
        border: 1px solid #d0d7dc;
        border-radius: 6px;
        margin-top: 10px;
        padding: 15px;
        font-size: 10pt;
        color: #333;
    }

    QGroupBox::title {
        color: #2d7ff9;
        padding: 0 8px;
    }

    QProgressBar {
        border: 1px solid #d0d7dc;
        border-radius: 4px;
        text-align: center;
        height: 8px;
    }

    QProgressBar::chunk {
        background-color: #2d7ff9;
        border-radius: 3px;
    }

    QLabel {
        color: #333;
        font-size: 9pt;
    }

    QLabel#TitleLabel {
        font-size: 14pt;
        font-weight: bold;
        color: #2d7ff9;
    }

    QLabel#SubTitleLabel {
        font-size: 11pt;
        font-weight: 500;
        color: #555;
    }

    QLabel#TipLabel {
        color: #e74c3c;
    }

    QLabel#SuccessLabel {
        color: #27ae60;
    }

    QLineEdit, QComboBox {
        border: 1px solid #d0d7dc;
        border-radius: 4px;
        padding: 6px;
        font-size: 9pt;
        background-color: white;
    }

    QLineEdit:focus, QComboBox:focus {
        border-color: #2d7ff9;
    }

    QTextEdit {
        border: 1px solid #d0d7dc;
        border-radius: 4px;
        padding: 6px;
        font-size: 9pt;
    }

    QSplitter::handle {
        background-color: #d0d7dc;
    }

    QMenu::item {
        padding: 5px 20px;
        font-size: 9pt;
    }

    QMenu::item:selected {
        background-color: #e8f0fe;
        color: #2d7ff9;
    }
    """
    
    def __init__(self):
        super().__init__()
        self.minecraft_dir = self.get_default_minecraft_dir()
        self.java_download_thread = None
        self.version_downloader = None
        self.current_version = None
        self.accounts = self.load_accounts()
        self.selected_account = None
        self.version_manifest = None
        self.java_installed = False
        self.init_ui()
        self.check_environment()
        self.load_local_versions()
        self.load_online_versions()
        self.init_tray_icon()
    
    def init_ui(self):
        """初始化界面"""
        self.setWindowTitle("我的世界启动器 - PCL2风格")
        self.setGeometry(100, 100, 1000, 650)
        self.setMinimumSize(900, 600)
        
        # 主布局
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(8)
        
        # 顶部信息栏
        top_bar = QFrame()
        top_bar.setStyleSheet("background-color: #2d7ff9; border-radius: 6px;")
        top_bar_layout = QHBoxLayout(top_bar)
        top_bar_layout.setContentsMargins(15, 10, 15, 10)
        
        # 标题
        title_label = QLabel("我的世界启动器")
        title_label.setObjectName("TitleLabel")
        title_label.setStyleSheet("color: white;")
        top_bar_layout.addWidget(title_label)
        
        # 右侧账号选择
        account_layout = QHBoxLayout()
        self.account_label = QLabel("未登录")
        self.account_label.setStyleSheet("color: white; font-size: 9pt;")
        self.switch_account_btn = QPushButton("切换账号")
        self.switch_account_btn.setObjectName("SecondaryBtn")
        self.switch_account_btn.setStyleSheet("color: white; background-color: rgba(255,255,255,0.2);")
        self.switch_account_btn.clicked.connect(self.show_account_menu)
        
        account_layout.addWidget(self.account_label)
        account_layout.addWidget(self.switch_account_btn)
        account_layout.setSpacing(10)
        top_bar_layout.addLayout(account_layout)
        top_bar_layout.addStretch()
        
        main_layout.addWidget(top_bar)
        
        # 标签页
        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.West)  # 左侧标签页，类似PCL2
        self.init_versions_tab()
        self.init_versions_download_tab()
        self.init_mods_tab()
        self.init_servers_tab()
        self.init_settings_tab()
        self.init_log_tab()
        main_layout.addWidget(self.tabs)
        
        # 底部状态栏
        self.statusBar().showMessage("就绪")
        
        # Java下载弹窗
        self.java_download_dialog = QWidget()
        self.java_download_dialog.setWindowTitle("Java 下载与安装")
        self.java_download_dialog.setGeometry(200, 200, 500, 200)
        self.java_download_dialog.setWindowModality(Qt.ApplicationModal)
        download_layout = QVBoxLayout(self.java_download_dialog)
        
        self.java_download_tip = QLabel("正在下载 Java 17（适配Minecraft的稳定版本）...")
        download_layout.addWidget(self.java_download_tip)
        
        self.java_download_progress = QProgressBar()
        self.java_download_progress.setValue(0)
        download_layout.addWidget(self.java_download_progress)
        
        btn_layout = QHBoxLayout()
        self.java_cancel_btn = QPushButton("取消下载", objectName="DangerBtn")
        self.java_cancel_btn.clicked.connect(self.cancel_java_download)
        self.java_open_folder_btn = QPushButton("打开下载目录")
        self.java_open_folder_btn.clicked.connect(self.open_java_download_dir)
        self.java_open_folder_btn.setEnabled(False)
        
        btn_layout.addWidget(self.java_cancel_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.java_open_folder_btn)
        download_layout.addLayout(btn_layout)
    
    def init_tray_icon(self):
        """初始化系统托盘图标"""
        self.tray_icon = QSystemTrayIcon(self)
        icon = QIcon()
        self.tray_icon.setIcon(icon)
        self.tray_icon.setToolTip("我的世界启动器")
        
        # 创建托盘菜单
        tray_menu = QMenu(self)
        
        show_action = QAction("显示", self)
        show_action.triggered.connect(self.show)
        tray_menu.addAction(show_action)
        
        exit_action = QAction("退出", self)
        exit_action.triggered.connect(QApplication.instance().quit)
        tray_menu.addAction(exit_action)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()
    
    def init_versions_tab(self):
        """版本管理标签页"""
        self.versions_tab = QWidget()
        layout = QVBoxLayout(self.versions_tab)
        
        # 分割器
        splitter = QSplitter(Qt.Horizontal)
        
        # 左侧版本列表
        versions_group = QGroupBox("已安装版本")
        versions_layout = QVBoxLayout(versions_group)
        self.local_versions_list = QListWidget()
        self.local_versions_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.local_versions_list.customContextMenuRequested.connect(self.show_version_context_menu)
        self.local_versions_list.itemClicked.connect(self.on_version_selected)
        
        versions_layout.addWidget(self.local_versions_list)
        splitter.addWidget(versions_group)
        
        # 右侧版本信息和操作
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        
        # 版本信息
        info_group = QGroupBox("版本信息")
        info_layout = QVBoxLayout(info_group)
        
        self.version_name_label = QLabel("版本名称: 未选择")
        self.version_type_label = QLabel("版本类型: -")
        self.version_date_label = QLabel("发布日期: -")
        self.version_path_label = QLabel("安装路径: -")
        
        info_layout.addWidget(self.version_name_label)
        info_layout.addWidget(self.version_type_label)
        info_layout.addWidget(self.version_date_label)
        info_layout.addWidget(self.version_path_label)
        info_layout.addStretch()
        
        # 启动选项
        launch_options_group = QGroupBox("启动选项")
        launch_options_layout = QVBoxLayout(launch_options_group)
        
        # 游戏设置
        game_settings_layout = QGridLayout()
        
        game_settings_layout.addWidget(QLabel("游戏标题:"), 0, 0)
        self.game_title_edit = QLineEdit("我的世界 - PCL2风格启动器")
        game_settings_layout.addWidget(self.game_title_edit, 0, 1)
        
        game_settings_layout.addWidget(QLabel("窗口大小:"), 1, 0)
        size_layout = QHBoxLayout()
        self.width_edit = QLineEdit("1024")
        self.height_edit = QLineEdit("768")
        size_layout.addWidget(self.width_edit)
        size_layout.addWidget(QLabel("x"))
        size_layout.addWidget(self.height_edit)
        game_settings_layout.addLayout(size_layout, 1, 1)
        
        game_settings_layout.addWidget(QLabel("额外参数:"), 2, 0)
        self.extra_args_edit = QLineEdit("-Dfml.ignoreInvalidMinecraftCertificates=true")
        game_settings_layout.addWidget(self.extra_args_edit, 2, 1)
        
        launch_options_layout.addLayout(game_settings_layout)
        
        # 启动按钮
        launch_btn_layout = QHBoxLayout()
        self.launch_btn = QPushButton("启动游戏")
        self.launch_btn.setEnabled(False)
        self.launch_btn.clicked.connect(self.launch_game)
        
        self.forge_btn = QPushButton("安装Forge")
        self.forge_btn.setObjectName("SecondaryBtn")
        self.forge_btn.setEnabled(False)
        self.forge_btn.clicked.connect(self.show_forge_install_dialog)
        
        self.fabric_btn = QPushButton("安装Fabric")
        self.fabric_btn.setObjectName("SecondaryBtn")
        self.fabric_btn.setEnabled(False)
        self.fabric_btn.clicked.connect(self.show_fabric_install_dialog)
        
        launch_btn_layout.addWidget(self.launch_btn)
        launch_btn_layout.addWidget(self.forge_btn)
        launch_btn_layout.addWidget(self.fabric_btn)
        
        launch_options_layout.addLayout(launch_btn_layout)
        
        right_layout.addWidget(info_group)
        right_layout.addWidget(launch_options_group)
        right_layout.addStretch()
        
        splitter.addWidget(right_panel)
        splitter.setSizes([300, 600])  # 设置初始大小比例
        
        layout.addWidget(splitter)
        
        # 进度条
        self.version_progress = QProgressBar()
        self.version_progress.setValue(0)
        layout.addWidget(self.version_progress)
        
        self.tabs.addTab(self.versions_tab, "版本管理")
    
    def init_versions_download_tab(self):
        """版本下载标签页"""
        self.versions_download_tab = QWidget()
        layout = QVBoxLayout(self.versions_download_tab)
        
        # 版本筛选
        filter_layout = QHBoxLayout()
        
        self.version_type_combo = QComboBox()
        self.version_type_combo.addItems(["全部版本", "正式版", "快照版", "旧Alpha版", "旧Beta版"])
        self.version_type_combo.currentIndexChanged.connect(self.filter_versions)
        
        self.search_version_edit = QLineEdit()
        self.search_version_edit.setPlaceholderText("搜索版本...")
        self.search_version_edit.textChanged.connect(self.filter_versions)
        
        filter_layout.addWidget(QLabel("版本类型:"))
        filter_layout.addWidget(self.version_type_combo)
        filter_layout.addWidget(QLabel("搜索:"))
        filter_layout.addWidget(self.search_version_edit)
        filter_layout.addStretch()
        
        layout.addLayout(filter_layout)
        
        # 版本列表
        self.online_versions_table = QTableWidget()
        self.online_versions_table.setColumnCount(3)
        self.online_versions_table.setHorizontalHeaderLabels(["版本名称", "类型", "发布日期"])
        self.online_versions_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.online_versions_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.online_versions_table.customContextMenuRequested.connect(self.show_online_version_context_menu)
        layout.addWidget(self.online_versions_table)
        
        # 下载按钮
        btn_layout = QHBoxLayout()
        self.download_selected_btn = QPushButton("下载选中版本")
        self.download_selected_btn.clicked.connect(self.download_selected_version)
        btn_layout.addWidget(self.download_selected_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        # 下载进度
        self.download_progress = QProgressBar()
        self.download_progress.setValue(0)
        layout.addWidget(self.download_progress)
        
        self.tabs.addTab(self.versions_download_tab, "版本下载")
    
    def init_mods_tab(self):
        """Mod管理标签页"""
        self.mods_tab = QWidget()
        layout = QVBoxLayout(self.mods_tab)
        
        # 版本选择
        version_select_layout = QHBoxLayout()
        self.mod_version_combo = QComboBox()
        self.refresh_mods_btn = QPushButton("刷新Mod列表")
        self.refresh_mods_btn.clicked.connect(self.refresh_mod_list)
        version_select_layout.addWidget(QLabel("选择版本:"))
        version_select_layout.addWidget(self.mod_version_combo)
        version_select_layout.addWidget(self.refresh_mods_btn)
        version_select_layout.addStretch()
        
        layout.addLayout(version_select_layout)
        
        # Mod列表
        self.mods_table = QTableWidget()
        self.mods_table.setColumnCount(3)
        self.mods_table.setHorizontalHeaderLabels(["Mod名称", "版本", "状态"])
        self.mods_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.mods_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.mods_table.customContextMenuRequested.connect(self.show_mod_context_menu)
        layout.addWidget(self.mods_table)
        
        # 操作按钮
        btn_layout = QHBoxLayout()
        self.open_mods_folder_btn = QPushButton("打开Mods文件夹")
        self.open_mods_folder_btn.clicked.connect(self.open_mods_folder)
        
        self.enable_all_mods_btn = QPushButton("启用全部")
        self.enable_all_mods_btn.setObjectName("SecondaryBtn")
        self.enable_all_mods_btn.clicked.connect(lambda: self.set_all_mods_state(True))
        
        self.disable_all_mods_btn = QPushButton("禁用全部")
        self.disable_all_mods_btn.setObjectName("SecondaryBtn")
        self.disable_all_mods_btn.clicked.connect(lambda: self.set_all_mods_state(False))
        
        btn_layout.addWidget(self.open_mods_folder_btn)
        btn_layout.addWidget(self.enable_all_mods_btn)
        btn_layout.addWidget(self.disable_all_mods_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        self.tabs.addTab(self.mods_tab, "Mod管理")
    
    def init_servers_tab(self):
        """服务器标签页"""
        self.servers_tab = QWidget()
        layout = QVBoxLayout(self.servers_tab)
        
        # 服务器列表
        self.servers_list = QTreeWidget()
        self.servers_list.setHeaderLabel("服务器列表")
        self.servers_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.servers_list.customContextMenuRequested.connect(self.show_server_context_menu)
        layout.addWidget(self.servers_list)
        
        # 服务器操作
        btn_layout = QHBoxLayout()
        self.add_server_btn = QPushButton("添加服务器")
        self.add_server_btn.clicked.connect(self.add_server)
        
        self.edit_server_btn = QPushButton("编辑服务器")
        self.edit_server_btn.setObjectName("SecondaryBtn")
        self.edit_server_btn.clicked.connect(self.edit_server)
        
        self.delete_server_btn = QPushButton("删除服务器")
        self.delete_server_btn.setObjectName("DangerBtn")
        self.delete_server_btn.clicked.connect(self.delete_server)
        
        btn_layout.addWidget(self.add_server_btn)
        btn_layout.addWidget(self.edit_server_btn)
        btn_layout.addWidget(self.delete_server_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        self.tabs.addTab(self.servers_tab, "服务器")
    
    def init_settings_tab(self):
        """设置标签页"""
        self.settings_tab = QWidget()
        layout = QVBoxLayout(self.settings_tab)
        
        # 滚动区域
        scroll_widget = QWidget()
        scroll_layout = QVBoxLayout(scroll_widget)
        
        # 游戏路径设置
        path_group = QGroupBox("游戏目录设置")
        path_layout = QHBoxLayout(path_group)
        self.path_edit = QLineEdit(self.minecraft_dir)
        self.browse_path_btn = QPushButton("浏览...")
        self.browse_path_btn.clicked.connect(self.browse_minecraft_dir)
        path_layout.addWidget(self.path_edit)
        path_layout.addWidget(self.browse_path_btn)
        
        # Java路径设置
        java_group = QGroupBox("Java路径设置")
        java_layout = QHBoxLayout(java_group)
        self.java_path_edit = QLineEdit(self.find_java_path())
        self.browse_java_btn = QPushButton("浏览...")
        self.browse_java_btn.clicked.connect(self.browse_java_dir)
        self.download_java_btn = QPushButton("下载Java")
        self.download_java_btn.clicked.connect(self.start_java_download)
        java_layout.addWidget(self.java_path_edit)
        java_layout.addWidget(self.browse_java_btn)
        java_layout.addWidget(self.download_java_btn)
        
        # 内存设置
        memory_group = QGroupBox("内存设置 (MB)")
        memory_layout = QHBoxLayout(memory_group)
        self.min_memory_edit = QLineEdit("512")
        self.max_memory_edit = QLineEdit("2048")
        memory_layout.addWidget(QLabel("最小:"))
        memory_layout.addWidget(self.min_memory_edit)
        memory_layout.addWidget(QLabel("最大:"))
        memory_layout.addWidget(self.max_memory_edit)
        memory_layout.addStretch()
        
        # 启动设置
        launch_group = QGroupBox("启动设置")
        launch_layout = QVBoxLayout(launch_group)
        
        self.auto_close_launcher_check = QCheckBox("启动游戏后自动关闭启动器")
        self.auto_close_launcher_check.setChecked(True)
        
        self.show_console_check = QCheckBox("显示游戏控制台")
        self.show_console_check.setChecked(False)
        
        launch_layout.addWidget(self.auto_close_launcher_check)
        launch_layout.addWidget(self.show_console_check)
        
        # 账号管理
        account_group = QGroupBox("账号管理")
        account_layout = QVBoxLayout(account_group)
        
        self.accounts_list = QListWidget()
        self.refresh_accounts_btn = QPushButton("刷新账号列表")
        self.refresh_accounts_btn.clicked.connect(self.refresh_accounts_list)
        self.add_account_btn = QPushButton("添加账号")
        self.add_account_btn.clicked.connect(self.add_account)
        self.remove_account_btn = QPushButton("移除选中账号", objectName="DangerBtn")
        self.remove_account_btn.clicked.connect(self.remove_account)
        
        account_btns_layout = QHBoxLayout()
        account_btns_layout.addWidget(self.refresh_accounts_btn)
        account_btns_layout.addWidget(self.add_account_btn)
        account_btns_layout.addWidget(self.remove_account_btn)
        
        account_layout.addWidget(self.accounts_list)
        account_layout.addLayout(account_btns_layout)
        
        # 保存设置按钮
        self.save_settings_btn = QPushButton("保存设置")
        self.save_settings_btn.clicked.connect(self.save_settings)
        
        # 添加到滚动布局
        scroll_layout.addWidget(path_group)
        scroll_layout.addWidget(java_group)
        scroll_layout.addWidget(memory_group)
        scroll_layout.addWidget(launch_group)
        scroll_layout.addWidget(account_group)
        scroll_layout.addWidget(self.save_settings_btn)
        scroll_layout.addStretch()
        
        # 添加滚动区域到主布局
        scroll_area = QFrame()
        scroll_area.setLayout(scroll_layout)
        layout.addWidget(scroll_area)
        
        self.tabs.addTab(self.settings_tab, "设置")
    
    def init_log_tab(self):
        """日志标签页"""
        self.log_tab = QWidget()
        layout = QVBoxLayout(self.log_tab)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        layout.addWidget(self.log_text)
        
        btn_layout = QHBoxLayout()
        self.clear_log_btn = QPushButton("清空日志")
        self.clear_log_btn.setObjectName("SecondaryBtn")
        self.clear_log_btn.clicked.connect(self.clear_log)
        
        self.save_log_btn = QPushButton("保存日志")
        self.save_log_btn.setObjectName("SecondaryBtn")
        self.save_log_btn.clicked.connect(self.save_log)
        
        btn_layout.addWidget(self.clear_log_btn)
        btn_layout.addWidget(self.save_log_btn)
        btn_layout.addStretch()
        layout.addLayout(btn_layout)
        
        self.tabs.addTab(self.log_tab, "日志")
    
    # 环境检查相关方法
    def check_environment(self):
        """检查运行环境"""
        # 确保必要目录存在（使用用户可访问的路径，避免需要管理员权限）
        app_data_dir = os.path.join(os.path.expanduser("~"), ".minecraft_pcl2")
        os.makedirs(app_data_dir, exist_ok=True)
        os.makedirs(os.path.join(self.minecraft_dir, "versions"), exist_ok=True)
        os.makedirs(os.path.join(self.minecraft_dir, "mods"), exist_ok=True)
        os.makedirs(os.path.join(self.minecraft_dir, "resourcepacks"), exist_ok=True)
        os.makedirs(os.path.join(app_data_dir, "temp"), exist_ok=True)
        
        # 检查Java
        java_path = self.find_java_path()
        self.java_installed = bool(java_path and os.path.exists(java_path))
        
        if not self.java_installed:
            reply = QMessageBox.question(
                self, "Java环境缺失", 
                "未检测到可用的Java环境！\nJava是Minecraft运行的必要组件，推荐安装Java 17\n\n是否自动下载并安装？",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel
            )
            if reply == QMessageBox.Yes:
                self.start_java_download()
            elif reply == QMessageBox.No:
                manual_url = "https://adoptium.net/temurin/releases/?version=17"
                QMessageBox.information(
                    self, "手动下载Java", 
                    f"请手动下载Java 17并安装：\n{manual_url}\n\n安装后在「设置」-「Java路径」中指定java.exe路径"
                )
                webbrowser.open(manual_url)
    
    def start_java_download(self):
        """启动Java下载"""
        self.java_download_dir = os.path.join(os.path.expanduser("~"), ".minecraft_pcl2", "java")
        self.java_download_thread = JavaDownloadThread(self.java_download_dir)
        
        self.java_download_thread.progress_updated.connect(self.update_java_download_progress)
        self.java_download_thread.download_finished.connect(self.on_java_download_finished)
        self.java_download_thread.download_canceled.connect(self.on_java_download_canceled)
        
        self.java_download_progress.setValue(0)
        self.java_open_folder_btn.setEnabled(False)
        self.java_download_dialog.show()
        
        self.java_download_thread.start()
        self.statusBar().showMessage("正在下载Java安装包...")
        self.add_log("开始下载Java安装包")
    
    def update_java_download_progress(self, progress):
        """更新Java下载进度"""
        self.java_download_progress.setValue(progress)
        self.java_download_tip.setText(f"正在下载 Java 17（{progress}%）...")
    
    def on_java_download_finished(self, success, message, installer_path):
        """Java下载完成回调"""
        self.java_cancel_btn.setEnabled(False)
        self.java_open_folder_btn.setEnabled(True)
        
        if success:
            self.java_download_tip.setText(f"下载成功：{os.path.basename(installer_path)}")
            self.statusBar().showMessage("Java安装包下载完成，正在打开安装程序...")
            self.add_log(f"Java安装包下载完成：{installer_path}")
            
            try:
                # 不使用需要管理员权限的安装方式，而是让用户手动安装
                if platform.system() == "Windows":
                    os.startfile(os.path.dirname(installer_path))
                elif platform.system() == "Darwin":
                    subprocess.run(["open", os.path.dirname(installer_path)])
                else:
                    subprocess.run(["xdg-open", os.path.dirname(installer_path)])
                
                QMessageBox.information(
                    self, "安装引导", 
                    f"Java安装包已下载至：\n{installer_path}\n\n请手动运行安装程序完成安装"
                )
                
                self.java_download_dialog.hide()
                QTimer.singleShot(2000, self.refresh_java_detection)
            
            except Exception as e:
                QMessageBox.warning(
                    self, "打开失败", 
                    f"无法自动打开下载目录：{str(e)}\n请手动打开下载目录并安装"
                )
        else:
            self.java_download_tip.setText(f"下载失败：{message}")
            self.statusBar().showMessage(f"Java下载失败：{message}")
            self.add_log(f"Java下载失败：{message}")
            reply = QMessageBox.warning(self, "下载失败", message + "\n是否重试？", QMessageBox.Retry | QMessageBox.Cancel)
            if reply == QMessageBox.Retry:
                self.start_java_download()
    
    def on_java_download_canceled(self):
        """Java下载取消回调"""
        self.java_download_tip.setText("下载已取消")
        self.java_cancel_btn.setEnabled(False)
        self.java_open_folder_btn.setEnabled(True)
        self.statusBar().showMessage("Java下载已取消")
        self.add_log("Java下载已取消")
    
    def cancel_java_download(self):
        """取消Java下载"""
        if self.java_download_thread and self.java_download_thread.isRunning():
            self.java_download_thread.cancel_download()
    
    def open_java_download_dir(self):
        """打开Java下载目录"""
        if os.path.exists(self.java_download_dir):
            if platform.system() == "Windows":
                os.startfile(self.java_download_dir)
            elif platform.system() == "Darwin":
                subprocess.run(["open", self.java_download_dir])
            else:
                subprocess.run(["xdg-open", self.java_download_dir])
        else:
            QMessageBox.warning(self, "目录不存在", "下载目录不存在")
    
    def refresh_java_detection(self):
        """重新检测Java路径"""
        new_java_path = self.find_java_path()
        if new_java_path and os.path.exists(new_java_path):
            self.java_path_edit.setText(new_java_path)
            self.java_installed = True
            QMessageBox.information(self, "检测成功", f"已找到Java路径：\n{new_java_path}")
            self.statusBar().showMessage("Java环境检测成功")
            self.add_log(f"Java环境检测成功：{new_java_path}")
        else:
            QMessageBox.warning(
                self, "检测失败", 
                "未找到Java安装路径！\n请确认安装完成，并在「设置」-「Java路径」中手动指定"
            )
            self.tabs.setCurrentIndex(4)  # 切换到设置标签页
    
    # 版本管理相关方法
    def load_local_versions(self):
        """加载本地已安装的版本"""
        self.local_versions_list.clear()
        self.mod_version_combo.clear()
        
        versions_dir = os.path.join(self.minecraft_dir, "versions")
        if not os.path.exists(versions_dir):
            return
        
        versions = []
        for version in os.listdir(versions_dir):
            version_path = os.path.join(versions_dir, version)
            if os.path.isdir(version_path):
                json_file = os.path.join(version_path, f"{version}.json")
                jar_file = os.path.join(version_path, f"{version}.jar")
                if os.path.exists(json_file) and os.path.exists(jar_file):
                    versions.append(version)
                    self.mod_version_combo.addItem(version)
        
        # 按版本号排序（尝试按数字排序）
        versions.sort(reverse=True, key=self.version_sort_key)
        
        for version in versions:
            self.local_versions_list.addItem(version)
        
        # 如果有版本，默认选中第一个
        if versions:
            self.local_versions_list.setCurrentRow(0)
            self.on_version_selected(self.local_versions_list.item(0))
    
    def version_sort_key(self, version):
        """版本排序的辅助函数"""
        try:
            # 尝试分割版本号为数字列表用于排序
            parts = []
            for part in version.replace("-", ".").split("."):
                if part.isdigit():
                    parts.append(int(part))
                else:
                    parts.append(part)
            return parts
        except:
            return version
    
    def load_online_versions(self):
        """加载在线版本列表"""
        self.add_log("正在获取版本清单...")
        try:
            version_manifest_url = "https://launchermeta.mojang.com/mc/game/version_manifest.json"
            response = requests.get(version_manifest_url, timeout=10)
            response.raise_for_status()
            self.version_manifest = response.json()
            
            # 解析版本信息
            versions = []
            for ver in self.version_manifest["versions"]:
                versions.append(VersionInfo(
                    ver["id"],
                    ver["type"],
                    ver["releaseTime"],
                    ver["url"]
                ))
            
            # 显示到表格
            self.populate_versions_table(versions)
            self.add_log(f"成功获取版本清单，共{len(versions)}个版本")
            
        except Exception as e:
            self.add_log(f"获取版本清单失败：{str(e)}")
            QMessageBox.warning(self, "获取失败", f"无法获取版本清单：{str(e)}")
    
    def populate_versions_table(self, versions):
        """填充版本表格"""
        self.online_versions_table.setRowCount(len(versions))
        
        for row, version in enumerate(versions):
            # 转换版本类型为中文
            type_map = {
                "release": "正式版",
                "snapshot": "快照版",
                "old_alpha": "旧Alpha版",
                "old_beta": "旧Beta版"
            }
            display_type = type_map.get(version.version_type, version.version_type)
            
            # 格式化日期
            display_date = version.release_time.split("T")[0]
            
            # 添加到表格
            self.online_versions_table.setItem(row, 0, QTableWidgetItem(version.version_id))
            self.online_versions_table.setItem(row, 1, QTableWidgetItem(display_type))
            self.online_versions_table.setItem(row, 2, QTableWidgetItem(display_date))
    
    def filter_versions(self):
        """根据筛选条件过滤版本"""
        if not self.version_manifest:
            return
            
        filter_type = self.version_type_combo.currentText()
        search_text = self.search_version_edit.text().lower()
        
        filtered_versions = []
        for ver in self.version_manifest["versions"]:
            # 类型过滤
            type_map = {
                "release": "正式版",
                "snapshot": "快照版",
                "old_alpha": "旧Alpha版",
                "old_beta": "旧Beta版"
            }
            display_type = type_map.get(ver["type"], ver["type"])
            
            if filter_type != "全部版本" and display_type != filter_type:
                continue
                
            # 搜索过滤
            if search_text and search_text not in ver["id"].lower():
                continue
                
            filtered_versions.append(VersionInfo(
                ver["id"],
                ver["type"],
                ver["releaseTime"],
                ver["url"]
            ))
        
        self.populate_versions_table(filtered_versions)
    
    def on_version_selected(self, item):
        """当选择版本时"""
        if not item:
            return
            
        version = item.text()
        self.current_version = version
        self.version_name_label.setText(f"版本名称: {version}")
        
        # 确定版本类型
        if version.startswith(("forge-", "fabric-")):
            self.version_type_label.setText("版本类型: 模组版本")
        else:
            self.version_type_label.setText("版本类型: 原版")
        
        # 版本路径
        version_path = os.path.join(self.minecraft_dir, "versions", version)
        self.version_path_label.setText(f"安装路径: {version_path}")
        
        # 尝试获取发布日期
        self.version_date_label.setText("发布日期: 未知")
        version_json = os.path.join(version_path, f"{version}.json")
        if os.path.exists(version_json):
            try:
                with open(version_json, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    release_time = data.get('releaseTime', '未知')[:10]
                    self.version_date_label.setText(f"发布日期: {release_time}")
            except:
                pass
        
        # 启用按钮
        self.launch_btn.setEnabled(True)
        self.forge_btn.setEnabled(not version.startswith(("forge-", "fabric-")))
        self.fabric_btn.setEnabled(not version.startswith(("forge-", "fabric-")))
        
        # 更新Mod列表
        self.mod_version_combo.setCurrentText(version)
        self.refresh_mod_list()
    
    def show_version_context_menu(self, position):
        """显示版本右键菜单"""
        item = self.local_versions_list.itemAt(position)
        if not item:
            return
            
        menu = QMenu()
        
        delete_action = QAction("删除此版本", self)
        delete_action.triggered.connect(lambda: self.delete_version(item.text()))
        
        open_folder_action = QAction("打开版本文件夹", self)
        open_folder_action.triggered.connect(lambda: self.open_version_folder(item.text()))
        
        menu.addAction(delete_action)
        menu.addAction(open_folder_action)
        menu.exec_(self.local_versions_list.mapToGlobal(position))
    
    def delete_version(self, version):
        """删除版本"""
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除版本 {version} 吗？\n此操作不可恢复！",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
            
        version_path = os.path.join(self.minecraft_dir, "versions", version)
        try:
            shutil.rmtree(version_path)
            self.add_log(f"已删除版本: {version}")
            self.load_local_versions()
        except Exception as e:
            self.add_log(f"删除版本失败: {str(e)}")
            QMessageBox.warning(self, "删除失败", f"无法删除版本：{str(e)}")
    
    def open_version_folder(self, version):
        """打开版本文件夹"""
        version_path = os.path.join(self.minecraft_dir, "versions", version)
        if os.path.exists(version_path):
            if platform.system() == "Windows":
                os.startfile(version_path)
            elif platform.system() == "Darwin":
                subprocess.run(["open", version_path])
            else:
                subprocess.run(["xdg-open", version_path])
        else:
            QMessageBox.warning(self, "文件夹不存在", "版本文件夹不存在")
    
    def download_selected_version(self):
        """下载选中的版本"""
        selected_items = self.online_versions_table.selectedItems()
        if not selected_items:
            QMessageBox.warning(self, "提示", "请先选择一个版本")
            return
            
        # 获取选中的版本ID
        row = selected_items[0].row()
        version_id = self.online_versions_table.item(row, 0).text()
        
        # 查找版本信息
        version_info = None
        for ver in self.version_manifest["versions"]:
            if ver["id"] == version_id:
                version_info = VersionInfo(
                    ver["id"],
                    ver["type"],
                    ver["releaseTime"],
                    ver["url"]
                )
                break
                
        if not version_info:
            QMessageBox.warning(self, "错误", "未找到版本信息")
            return
            
        # 检查是否已安装
        version_path = os.path.join(self.minecraft_dir, "versions", version_id)
        if os.path.exists(version_path):
            QMessageBox.information(self, "已安装", f"版本 {version_id} 已安装")
            return
            
        # 确认下载
        reply = QMessageBox.question(
            self, "确认下载", 
            f"即将下载 Minecraft {version_id}\n是否继续？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
            
        # 开始下载
        self.version_downloader = VersionDownloader(self.minecraft_dir, version_info)
        self.version_downloader.progress_updated.connect(self.download_progress.setValue)
        self.version_downloader.download_finished.connect(self.on_version_downloaded)
        self.version_downloader.start()
        self.download_selected_btn.setEnabled(False)
        self.statusBar().showMessage(f"正在下载版本 {version_id}...")
        self.add_log(f"开始下载版本: {version_id}")
    
    def on_version_downloaded(self, success, message, path):
        """版本下载完成回调"""
        self.download_selected_btn.setEnabled(True)
        self.download_progress.setValue(0)
        
        if success:
            self.add_log(message)
            QMessageBox.information(self, "成功", message)
            self.load_local_versions()
        else:
            self.add_log(f"版本下载失败: {message}")
            QMessageBox.critical(self, "下载失败", f"版本下载失败：{message}")
            
        self.statusBar().showMessage("就绪")
    
    def show_online_version_context_menu(self, position):
        """显示在线版本右键菜单"""
        item = self.online_versions_table.itemAt(position)
        if not item:
            return
            
        menu = QMenu()
        
        download_action = QAction("下载此版本", self)
        download_action.triggered.connect(lambda: self.download_version_from_context(position))
        
        menu.addAction(download_action)
        menu.exec_(self.online_versions_table.mapToGlobal(position))
    
    def download_version_from_context(self, position):
        """从右键菜单下载版本"""
        item = self.online_versions_table.itemAt(position)
        if not item:
            return
            
        row = item.row()
        self.online_versions_table.selectRow(row)
        self.download_selected_version()
    
    # 游戏启动相关方法
    def launch_game(self):
        """启动游戏"""
        if not self.current_version:
            QMessageBox.warning(self, "提示", "请先选择游戏版本")
            return
            
        java_path = self.java_path_edit.text().strip()
        if not java_path or not os.path.exists(java_path):
            QMessageBox.warning(
                self, "Java错误", 
                "Java路径无效！\n请在「设置」-「Java路径」中指定正确的java.exe路径"
            )
            self.tabs.setCurrentIndex(4)
            return
            
        version = self.current_version
        version_dir = os.path.join(self.minecraft_dir, "versions", version)
        jar_file = os.path.join(version_dir, f"{version}.jar")
        json_file = os.path.join(version_dir, f"{version}.json")
        
        if not os.path.exists(jar_file) or not os.path.exists(json_file):
            QMessageBox.warning(
                self, "版本残缺", 
                f"版本 {version} 文件不完整！\n请删除该版本后重新下载"
            )
            return
        
        try:
            min_mem = int(self.min_memory_edit.text().strip())
            max_mem = int(self.max_memory_edit.text().strip())
            if min_mem < 256 or max_mem < min_mem or max_mem > 16384:
                raise ValueError("内存设置超出合理范围")
        except ValueError:
            QMessageBox.warning(
                self, "内存错误", 
                "内存设置无效！\n请输入数字（最小256，最大16384，且最大≥最小）"
            )
            return
        
        try:
            width = int(self.width_edit.text().strip())
            height = int(self.height_edit.text().strip())
            if width < 800 or height < 600:
                raise ValueError("窗口尺寸太小")
        except ValueError:
            QMessageBox.warning(
                self, "窗口大小错误", 
                "窗口大小设置无效！\n请输入有效的数字（最小800x600）"
            )
            return
        
        # 准备启动命令
        username = self.selected_account if self.selected_account else "Player"
        
        cmd = [
            java_path,
            f"-Xms{min_mem}M",
            f"-Xmx{max_mem}M",
            "-jar", jar_file,
            "--version", version,
            "--gameDir", self.minecraft_dir,
            "--assetsDir", os.path.join(self.minecraft_dir, "assets"),
            "--username", username,
            "--width", str(width),
            "--height", str(height),
            self.extra_args_edit.text()
        ]
        
        # 过滤空参数
        cmd = [arg for arg in cmd if arg.strip()]
        
        try:
            # 记录启动日志
            log_path = os.path.join(self.minecraft_dir, "launcher.log")
            with open(log_path, 'a', encoding='utf-8') as f:
                f.write(f"[{datetime.now()}] 启动命令: {' '.join(cmd)}\n")
            
            self.add_log(f"启动游戏: {version}")
            self.add_log(f"启动命令: {' '.join(cmd)}")
            
            # 启动游戏（不使用管理员权限）
            subprocess.Popen(cmd, cwd=self.minecraft_dir)
            
            # 如果设置了自动关闭，则关闭启动器
            if self.auto_close_launcher_check.isChecked():
                QApplication.instance().quit()
            else:
                self.statusBar().showMessage(f"游戏 {version} 已启动")
                QMessageBox.information(self, "启动成功", f"游戏 {version} 已启动")
                
        except Exception as e:
            self.add_log(f"启动失败: {str(e)}")
            QMessageBox.critical(
                self, "启动失败", 
                f"无法启动游戏：\n{str(e)}"
            )
    
    # Forge和Fabric安装相关方法
    def show_forge_install_dialog(self):
        """显示Forge安装对话框"""
        if not self.current_version:
            return
            
        # Forge版本映射表
        forge_versions = {
            "1.20.4": ["49.0.12"],
            "1.20.1": ["47.1.0"],
            "1.19.4": ["45.1.0"],
            "1.18.2": ["40.1.0"],
            "1.17.1": ["37.0.104"],
            "1.16.5": ["36.2.39"],
            "1.15.2": ["31.2.38"],
            "1.14.4": ["28.2.26"],
            "1.13.2": ["25.0.223"],
            "1.12.2": ["14.23.5.2860"]
        }
        
        # 提取基础版本号
        base_version = self.current_version.split("-")[0]
        
        # 检查是否有可用的Forge版本
        if base_version not in forge_versions:
            QMessageBox.warning(
                self, "不支持", 
                f"暂不支持为 {self.current_version} 安装Forge\n请尝试其他版本"
            )
            return
            
        # 创建选择对话框
        forge_version, ok = QInputDialog.getItem(
            self, "选择Forge版本",
            f"为 {self.current_version} 选择Forge版本:",
            forge_versions[base_version],
            0, False
        )
        
        if ok and forge_version:
            self.install_forge(base_version, forge_version)
    
    def install_forge(self, mc_version, forge_version):
        """安装Forge"""
        java_path = self.java_path_edit.text().strip()
        if not java_path or not os.path.exists(java_path):
            QMessageBox.warning(
                self, "Java错误", 
                "Java路径无效！\n请在「设置」-「Java路径」中指定正确的java.exe路径"
            )
            self.tabs.setCurrentIndex(4)
            return
        
        # 确认安装
        reply = QMessageBox.question(
            self, "确认安装", 
            f"即将为 Minecraft {mc_version} 安装 Forge {forge_version}\n是否继续？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        
        # 开始安装
        self.forge_installer = ForgeInstaller(
            self.minecraft_dir, mc_version, forge_version, java_path
        )
        self.forge_installer.progress_updated.connect(self.version_progress.setValue)
        self.forge_installer.install_finished.connect(self.on_forge_installed)
        self.forge_installer.start()
        self.forge_btn.setEnabled(False)
        self.fabric_btn.setEnabled(False)
        self.statusBar().showMessage(f"正在安装Forge {forge_version}...")
        self.add_log(f"开始安装Forge {forge_version} for {mc_version}")
    
    def on_forge_installed(self, success, message):
        """Forge安装完成回调"""
        self.forge_btn.setEnabled(True)
        self.fabric_btn.setEnabled(True)
        self.version_progress.setValue(0)
        
        if success:
            self.add_log(message)
            QMessageBox.information(
                self, "安装成功", 
                f"{message}\n\n请在版本列表中选择带forge前缀的版本启动"
            )
            self.load_local_versions()
        else:
            self.add_log(f"Forge安装失败: {message}")
            QMessageBox.critical(self, "安装失败", f"Forge安装失败：{message}")
            
        self.statusBar().showMessage("就绪")
    
    def show_fabric_install_dialog(self):
        """显示Fabric安装对话框"""
        if not self.current_version:
            return
            
        # 提取基础版本号
        base_version = self.current_version.split("-")[0]
        
        # Fabric版本
        fabric_versions = ["0.15.11"]
        
        # 创建选择对话框
        fabric_version, ok = QInputDialog.getItem(
            self, "选择Fabric版本",
            f"为 {self.current_version} 选择Fabric版本:",
            fabric_versions,
            0, False
        )
        
        if ok and fabric_version:
            self.install_fabric(base_version, fabric_version)
    
    def install_fabric(self, mc_version, fabric_version):
        """安装Fabric"""
        java_path = self.java_path_edit.text().strip()
        if not java_path or not os.path.exists(java_path):
            QMessageBox.warning(
                self, "Java错误", 
                "Java路径无效！\n请在「设置」-「Java路径」中指定正确的java.exe路径"
            )
            self.tabs.setCurrentIndex(4)
            return
        
        # 确认安装
        reply = QMessageBox.question(
            self, "确认安装", 
            f"即将为 Minecraft {mc_version} 安装 Fabric {fabric_version}\n是否继续？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        
        # 开始安装
        self.fabric_installer = FabricInstaller(
            self.minecraft_dir, mc_version, fabric_version, java_path
        )
        self.fabric_installer.progress_updated.connect(self.version_progress.setValue)
        self.fabric_installer.install_finished.connect(self.on_fabric_installed)
        self.fabric_installer.start()
        self.forge_btn.setEnabled(False)
        self.fabric_btn.setEnabled(False)
        self.statusBar().showMessage(f"正在安装Fabric {fabric_version}...")
        self.add_log(f"开始安装Fabric {fabric_version} for {mc_version}")
    
    def on_fabric_installed(self, success, message):
        """Fabric安装完成回调"""
        self.forge_btn.setEnabled(True)
        self.fabric_btn.setEnabled(True)
        self.version_progress.setValue(0)
        
        if success:
            self.add_log(message)
            QMessageBox.information(
                self, "安装成功", 
                f"{message}\n\n请在版本列表中选择带fabric前缀的版本启动"
            )
            self.load_local_versions()
        else:
            self.add_log(f"Fabric安装失败: {message}")
            QMessageBox.critical(self, "安装失败", f"Fabric安装失败：{message}")
            
        self.statusBar().showMessage("就绪")
    
    # Mod管理相关方法
    def refresh_mod_list(self):
        """刷新Mod列表"""
        selected_version = self.mod_version_combo.currentText()
        if not selected_version:
            return
            
        self.mods_table.setRowCount(0)
        
        # 检查是否是模组版本
        if not selected_version.startswith(("forge-", "fabric-")):
            self.mods_table.setRowCount(1)
            self.mods_table.setItem(0, 0, QTableWidgetItem("当前版本不是模组版本"))
            self.mods_table.setItem(0, 1, QTableWidgetItem(""))
            self.mods_table.setItem(0, 2, QTableWidgetItem("请安装Forge或Fabric"))
            return
        
        # 打开Mods文件夹
        mods_dir = os.path.join(self.minecraft_dir, "mods")
        if not os.path.exists(mods_dir):
            os.makedirs(mods_dir)
            return
        
        # 查找该版本的Mods（支持按版本分离的Mods文件夹）
        version_mods_dir = os.path.join(mods_dir, selected_version)
        if not os.path.exists(version_mods_dir):
            os.makedirs(version_mods_dir)
        
        # 列出所有Mod文件
        mod_files = []
        # 先检查版本专用Mods文件夹
        for f in os.listdir(version_mods_dir):
            if f.lower().endswith(".jar") or f.lower().endswith(".disabled"):
                mod_files.append((f, version_mods_dir))
        
        # 再检查通用Mods文件夹
        for f in os.listdir(mods_dir):
            if (f.lower().endswith(".jar") or f.lower().endswith(".disabled")) and not os.path.isdir(os.path.join(mods_dir, f)):
                mod_files.append((f, mods_dir))
        
        # 显示Mod列表
        for row, (mod_file, mod_path) in enumerate(mod_files):
            self.mods_table.setRowCount(row + 1)
            
            # 检查是否是禁用的Mod
            is_disabled = mod_file.lower().endswith(".disabled")
            display_name = mod_file[:-9] if is_disabled else mod_file
            status = "禁用" if is_disabled else "启用"
            
            # 尝试提取Mod版本（简单处理）
            mod_version = "未知"
            for part in display_name.split("-"):
                if "." in part and part.replace(".", "").isdigit():
                    mod_version = part
                    break
            
            self.mods_table.setItem(row, 0, QTableWidgetItem(display_name))
            self.mods_table.setItem(row, 1, QTableWidgetItem(mod_version))
            self.mods_table.setItem(row, 2, QTableWidgetItem(status))
            
            # 存储完整路径作为用户数据
            self.mods_table.item(row, 0).setData(Qt.UserRole, os.path.join(mod_path, mod_file))
    
    def show_mod_context_menu(self, position):
        """显示Mod右键菜单"""
        item = self.mods_table.itemAt(position)
        if not item:
            return
            
        row = item.row()
        mod_path = self.mods_table.item(row, 0).data(Qt.UserRole)
        if not mod_path:
            return
            
        menu = QMenu()
        
        # 启用/禁用切换
        is_disabled = mod_path.lower().endswith(".disabled")
        toggle_action = QAction("启用" if is_disabled else "禁用", self)
        toggle_action.triggered.connect(lambda: self.toggle_mod_state(row, mod_path))
        
        # 删除Mod
        delete_action = QAction("删除此Mod", self)
        delete_action.setObjectName("DangerBtn")
        delete_action.triggered.connect(lambda: self.delete_mod(mod_path))
        
        # 打开Mod文件位置
        open_action = QAction("打开文件位置", self)
        open_action.triggered.connect(lambda: self.open_mod_location(mod_path))
        
        menu.addAction(toggle_action)
        menu.addSeparator()
        menu.addAction(delete_action)
        menu.addAction(open_action)
        menu.exec_(self.mods_table.mapToGlobal(position))
    
    def toggle_mod_state(self, row, mod_path):
        """切换Mod启用/禁用状态"""
        try:
            if mod_path.lower().endswith(".disabled"):
                # 启用Mod
                new_path = mod_path[:-9]
                os.rename(mod_path, new_path)
                self.add_log(f"启用Mod: {os.path.basename(new_path)}")
            else:
                # 禁用Mod
                new_path = f"{mod_path}.disabled"
                os.rename(mod_path, new_path)
                self.add_log(f"禁用Mod: {os.path.basename(mod_path)}")
                
            self.refresh_mod_list()
        except Exception as e:
            self.add_log(f"切换Mod状态失败: {str(e)}")
            QMessageBox.warning(self, "操作失败", f"无法切换Mod状态：{str(e)}")
    
    def delete_mod(self, mod_path):
        """删除Mod"""
        mod_name = os.path.basename(mod_path)
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除Mod {mod_name} 吗？\n此操作不可恢复！",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
            
        try:
            os.remove(mod_path)
            self.add_log(f"删除Mod: {mod_name}")
            self.refresh_mod_list()
        except Exception as e:
            self.add_log(f"删除Mod失败: {str(e)}")
            QMessageBox.warning(self, "删除失败", f"无法删除Mod：{str(e)}")
    
    def open_mod_location(self, mod_path):
        """打开Mod所在位置"""
        mod_dir = os.path.dirname(mod_path)
        if os.path.exists(mod_dir):
            if platform.system() == "Windows":
                os.startfile(mod_dir)
            elif platform.system() == "Darwin":
                subprocess.run(["open", mod_dir])
            else:
                subprocess.run(["xdg-open", mod_dir])
        else:
            QMessageBox.warning(self, "文件夹不存在", "Mod所在文件夹不存在")
    
    def open_mods_folder(self):
        """打开Mods文件夹"""
        selected_version = self.mod_version_combo.currentText()
        if not selected_version:
            QMessageBox.warning(self, "提示", "请先选择游戏版本")
            return
        
        # 打开该版本的Mods文件夹
        mods_dir = os.path.join(self.minecraft_dir, "mods")
        version_mods_dir = os.path.join(mods_dir, selected_version)
        os.makedirs(version_mods_dir, exist_ok=True)
        
        try:
            if platform.system() == "Windows":
                os.startfile(version_mods_dir)
            elif platform.system() == "Darwin":
                subprocess.run(["open", version_mods_dir], check=True)
            else:
                subprocess.run(["xdg-open", version_mods_dir], check=True)
            self.statusBar().showMessage(f"已打开Mods文件夹：{version_mods_dir}")
            self.add_log(f"打开Mods文件夹：{version_mods_dir}")
        except Exception as e:
            QMessageBox.warning(
                self, "打开失败", 
                f"无法打开Mods文件夹：\n{str(e)}\n\n请手动访问：{version_mods_dir}"
            )
    
    def set_all_mods_state(self, enabled):
        """设置所有Mod的状态"""
        row_count = self.mods_table.rowCount()
        for row in range(row_count):
            item = self.mods_table.item(row, 0)
            if not item:
                continue
                
            mod_path = item.data(Qt.UserRole)
            if not mod_path:
                continue
                
            try:
                # 检查当前状态是否与目标状态一致
                is_disabled = mod_path.lower().endswith(".disabled")
                if (enabled and is_disabled) or (not enabled and not is_disabled):
                    self.toggle_mod_state(row, mod_path)
            except:
                continue
    
    # 服务器管理相关方法
    def load_servers(self):
        """加载服务器列表"""
        self.servers_list.clear()
        
        servers_file = os.path.join(self.minecraft_dir, "servers.dat")
        # 简化实现，实际应该解析servers.dat文件
        # 这里使用模拟数据
        sample_servers = [
            {"name": "本地测试服务器", "ip": "localhost:25565", "motd": "本地测试用服务器"},
            {"name": "Hypixel", "ip": "mc.hypixel.net", "motd": "最大的Minecraft服务器之一"},
            {"name": "Mineplex", "ip": "us.mineplex.com", "motd": "好玩的小游戏服务器"}
        ]
        
        for server in sample_servers:
            item = QTreeWidgetItem([server["name"], server["ip"]])
            item.setToolTip(0, server["motd"])
            self.servers_list.addTopLevelItem(item)
    
    def add_server(self):
        """添加服务器"""
        name, ok = QInputDialog.getText(self, "添加服务器", "请输入服务器名称:")
        if not ok or not name:
            return
            
        ip, ok = QInputDialog.getText(self, "添加服务器", "请输入服务器IP和端口:")
        if not ok or not ip:
            return
            
        # 添加到列表
        item = QTreeWidgetItem([name, ip])
        self.servers_list.addTopLevelItem(item)
        
        # 保存服务器列表（实际应保存到文件）
        self.add_log(f"添加服务器: {name} ({ip})")
        QMessageBox.information(self, "成功", f"已添加服务器: {name}")
    
    def edit_server(self):
        """编辑服务器"""
        selected_item = self.servers_list.currentItem()
        if not selected_item:
            QMessageBox.warning(self, "提示", "请先选择一个服务器")
            return
            
        current_name = selected_item.text(0)
        current_ip = selected_item.text(1)
        
        name, ok = QInputDialog.getText(self, "编辑服务器", "服务器名称:", text=current_name)
        if not ok or not name:
            return
            
        ip, ok = QInputDialog.getText(self, "编辑服务器", "服务器IP和端口:", text=current_ip)
        if not ok or not ip:
            return
            
        # 更新列表
        selected_item.setText(0, name)
        selected_item.setText(1, ip)
        
        self.add_log(f"编辑服务器: {name} ({ip})")
        QMessageBox.information(self, "成功", f"已更新服务器: {name}")
    
    def delete_server(self):
        """删除服务器"""
        selected_item = self.servers_list.currentItem()
        if not selected_item:
            QMessageBox.warning(self, "提示", "请先选择一个服务器")
            return
            
        name = selected_item.text(0)
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除服务器 {name} 吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
            
        # 从列表中删除
        index = self.servers_list.indexOfTopLevelItem(selected_item)
        self.servers_list.takeTopLevelItem(index)
        
        self.add_log(f"删除服务器: {name}")
        QMessageBox.information(self, "成功", f"已删除服务器: {name}")
    
    def show_server_context_menu(self, position):
        """显示服务器右键菜单"""
        item = self.servers_list.itemAt(position)
        if not item:
            return
            
        menu = QMenu()
        
        connect_action = QAction("连接到此服务器", self)
        connect_action.triggered.connect(lambda: self.connect_to_server(item))
        
        edit_action = QAction("编辑服务器", self)
        edit_action.triggered.connect(self.edit_server)
        
        delete_action = QAction("删除服务器", self)
        delete_action.setObjectName("DangerBtn")
        delete_action.triggered.connect(self.delete_server)
        
        menu.addAction(connect_action)
        menu.addSeparator()
        menu.addAction(edit_action)
        menu.addAction(delete_action)
        menu.exec_(self.servers_list.mapToGlobal(position))
    
    def connect_to_server(self, item):
        """连接到服务器"""
        server_name = item.text(0)
        server_ip = item.text(1)
        
        if not self.current_version:
            QMessageBox.warning(self, "提示", "请先在版本管理中选择一个版本")
            self.tabs.setCurrentIndex(0)
            return
            
        # 记录要连接的服务器（实际游戏启动时需要传入服务器参数）
        self.add_log(f"准备连接到服务器: {server_name} ({server_ip})")
        QMessageBox.information(
            self, "连接服务器", 
            f"即将启动游戏并连接到:\n{server_name}\n{server_ip}\n\n点击确定开始启动游戏"
        )
        
        # 启动游戏（实际应传入服务器参数）
        self.launch_game()
    
    # 账号管理相关方法
    def load_accounts(self):
        """加载账号列表"""
        accounts_file = os.path.join(os.path.expanduser("~"), ".minecraft_pcl2", "accounts.json")
        if os.path.exists(accounts_file):
            try:
                with open(accounts_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return []
    
    def save_accounts(self):
        """保存账号列表"""
        accounts_dir = os.path.join(os.path.expanduser("~"), ".minecraft_pcl2")
        os.makedirs(accounts_dir, exist_ok=True)
        accounts_file = os.path.join(accounts_dir, "accounts.json")
        
        try:
            with open(accounts_file, 'w', encoding='utf-8') as f:
                json.dump(self.accounts, f, indent=2)
            return True
        except Exception as e:
            self.add_log(f"保存账号失败: {str(e)}")
            return False
    
    def refresh_accounts_list(self):
        """刷新账号列表"""
        self.accounts_list.clear()
        for account in self.accounts:
            self.accounts_list.addItem(account["name"])
        
        # 如果有账号，默认选中第一个
        if self.accounts and not self.selected_account:
            self.selected_account = self.accounts[0]["name"]
            self.account_label.setText(f"已登录: {self.selected_account}")
            self.accounts_list.setCurrentRow(0)
    
    def add_account(self):
        """添加账号"""
        name, ok = QInputDialog.getText(self, "添加账号", "请输入用户名:")
        if not ok or not name:
            return
            
        # 检查是否已存在
        for account in self.accounts:
            if account["name"] == name:
                QMessageBox.warning(self, "已存在", f"账号 {name} 已存在")
                return
        
        # 添加新账号
        self.accounts.append({"name": name, "type": "offline"})
        
        # 保存并刷新列表
        if self.save_accounts():
            self.refresh_accounts_list()
            self.add_log(f"添加账号: {name}")
            QMessageBox.information(self, "成功", f"已添加账号: {name}")
    
    def remove_account(self):
        """移除账号"""
        current_item = self.accounts_list.currentItem()
        if not current_item:
            QMessageBox.warning(self, "提示", "请先选择一个账号")
            return
            
        name = current_item.text()
        
        # 确认删除
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除账号 {name} 吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply != QMessageBox.Yes:
            return
        
        # 从列表中移除
        self.accounts = [acc for acc in self.accounts if acc["name"] != name]
        
        # 如果删除的是当前选中账号，取消选中
        if self.selected_account == name:
            self.selected_account = None
            self.account_label.setText("未登录")
        
        # 保存并刷新列表
        if self.save_accounts():
            self.refresh_accounts_list()
            self.add_log(f"删除账号: {name}")
            QMessageBox.information(self, "成功", f"已删除账号: {name}")
    
    def show_account_menu(self):
        """显示账号菜单"""
        if not self.accounts:
            QMessageBox.information(self, "提示", "请先添加账号")
            self.tabs.setCurrentIndex(4)  # 切换到设置页面
            return
            
        # 创建账号选择菜单
        menu = QMenu()
        
        for account in self.accounts:
            action = QAction(account["name"], self)
            action.setCheckable(True)
            if self.selected_account == account["name"]:
                action.setChecked(True)
            action.triggered.connect(lambda checked, name=account["name"]: self.select_account(name))
        
        menu.addSeparator()
        manage_action = QAction("管理账号", self)
        manage_action.triggered.connect(lambda: self.tabs.setCurrentIndex(4))
        
        menu.addAction(manage_action)
        menu.exec_(self.switch_account_btn.mapToGlobal(QPoint(0, self.switch_account_btn.height())))
    
    def select_account(self, name):
        """选择账号"""
        self.selected_account = name
        self.account_label.setText(f"已登录: {name}")
        self.add_log(f"切换账号: {name}")
        
        # 更新列表选中状态
        for i in range(self.accounts_list.count()):
            if self.accounts_list.item(i).text() == name:
                self.accounts_list.setCurrentRow(i)
                break
    
    # 日志相关方法
    def add_log(self, message):
        """添加日志信息"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {message}")
        # 滚动到底部
        self.log_text.moveCursor(self.log_text.textCursor().End)
    
    def clear_log(self):
        """清空日志"""
        self.log_text.clear()
        self.add_log("日志已清空")
    
    def save_log(self):
        """保存日志"""
        log_content = self.log_text.toPlainText()
        if not log_content:
            QMessageBox.information(self, "提示", "日志为空，无需保存")
            return
            
        file_path, _ = QFileDialog.getSaveFileName(
            self, "保存日志", 
            os.path.join(os.path.expanduser("~"), f"launcher_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"),
            "文本文件 (*.txt);;所有文件 (*)"
        )
        
        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(log_content)
                self.add_log(f"日志已保存到: {file_path}")
                QMessageBox.information(self, "成功", "日志已保存")
            except Exception as e:
                self.add_log(f"保存日志失败: {str(e)}")
                QMessageBox.warning(self, "失败", f"无法保存日志：{str(e)}")
    
    # 设置相关方法
    def browse_minecraft_dir(self):
        """浏览Minecraft目录"""
        path = QFileDialog.getExistingDirectory(self, "选择Minecraft目录", self.minecraft_dir)
        if path:
            self.path_edit.setText(path)
    
    def browse_java_dir(self):
        """浏览Java目录"""
        filter_str = "Java可执行文件 (java.exe);;所有文件 (*)" if platform.system() == "Windows" else "Java可执行文件 (java);;所有文件 (*)"
        path, _ = QFileDialog.getOpenFileName(self, "选择Java可执行文件", self.java_path_edit.text(), filter_str)
        if path:
            self.java_path_edit.setText(path)
    
    def save_settings(self):
        """保存设置"""
        new_dir = self.path_edit.text().strip()
        if not new_dir or not os.path.exists(new_dir):
            QMessageBox.warning(self, "路径无效", "游戏目录不存在，请重新选择")
            return
        
        try:
            # 测试目录写入权限（不使用管理员权限）
            test_file = os.path.join(new_dir, "pcl2_test.txt")
            with open(test_file, 'w') as f:
                f.write("测试文件")
            os.remove(test_file)
        except PermissionError:
            QMessageBox.warning(self, "权限不足", "新目录无写入权限，请选择其他目录")
            return
        
        # 检查内存设置
        try:
            min_mem = int(self.min_memory_edit.text().strip())
            max_mem = int(self.max_memory_edit.text().strip())
            if min_mem < 256 or max_mem < min_mem or max_mem > 16384:
                raise ValueError("内存设置超出合理范围")
        except ValueError:
            QMessageBox.warning(
                self, "内存错误", 
                "内存设置无效！\n请输入数字（最小256，最大16384，且最大≥最小）"
            )
            return
        
        # 保存Java路径
        java_path = self.java_path_edit.text().strip()
        if java_path and not os.path.exists(java_path):
            reply = QMessageBox.question(
                self, "Java路径无效", 
                "Java路径不存在，仍要保存此设置吗？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply != QMessageBox.Yes:
                return
        
        # 应用设置
        if new_dir != self.minecraft_dir:
            self.minecraft_dir = new_dir
            self.load_local_versions()
            self.add_log(f"游戏目录已更改至: {new_dir}")
        
        self.add_log("设置已保存")
        QMessageBox.information(self, "成功", "设置已保存")
    
    # 工具方法
    def get_default_minecraft_dir(self):
        """获取默认Minecraft目录（用户可访问路径，避免需要管理员权限）"""
        home = os.path.expanduser("~")
        if platform.system() == "Windows":
            return os.path.join(os.environ.get("APPDATA", home), ".minecraft")
        elif platform.system() == "Darwin":
            return os.path.join(home, "Library", "Application Support", "minecraft")
        else:
            return os.path.join(home, ".minecraft")
    
    def find_java_path(self):
        """查找Java路径"""
        if platform.system() == "Windows":
            java_paths = [
                os.path.join(os.environ.get("ProgramFiles", ""), "Java", "*", "bin", "java.exe"),
                os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Java", "*", "bin", "java.exe"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Java", "*", "bin", "java.exe")
            ]
            for path_pattern in java_paths:
                matches = list(shutil.glob(path_pattern))
                valid_matches = [p for p in matches if "1.8." in p or "11." in p or "17." in p]
                if valid_matches:
                    return valid_matches[-1]
        elif platform.system() == "Darwin":
            try:
                java_home = subprocess.check_output(["/usr/libexec/java_home", "-v", "1.8+"], text=True).strip()
                return os.path.join(java_home, "bin", "java")
            except subprocess.CalledProcessError:
                pass
        else:
            for path in ["/usr/bin/java", "/usr/local/bin/java"]:
                if os.path.exists(path):
                    try:
                        version = subprocess.check_output([path, "-version"], stderr=subprocess.STDOUT, text=True)
                        if "1.8." in version or "11." in version or "17." in version:
                            return path
                    except:
                        pass
        return shutil.which("java") or ""
    
    def closeEvent(self, event):
        """窗口关闭事件"""
        if self.tray_icon.isVisible():
            QMessageBox.information(self, "最小化到托盘", "程序将继续在系统托盘运行")
            self.hide()
            event.ignore()
        else:
            event.accept()

            # 假设需要检查安装的依赖，这里以 requests 为例（你实际按需替换）
REQUIRED_DEPENDENCIES = ["requests"]  

def check_dependencies():
    missing = []
    for dep in REQUIRED_DEPENDENCIES:
        try:
            __import__(dep)
        except ImportError:
            missing.append(dep)
    return missing

def install_dependencies(deps):
    try:
        # 使用 pip 安装，这里假设系统环境里 pip 可直接调用，若有虚拟环境需调整
        subprocess.check_call([sys.executable, "-m", "pip", "install", *deps])
        return True
    except subprocess.CalledProcessError as e:
        print(f"安装依赖失败: {e}")
        return False

def show_dependency_dialog():
    app = QApplication(sys.argv) if not QApplication.instance() else QApplication.instance()
    
    missing_deps = check_dependencies()
    if not missing_deps:
        QMessageBox.information(None, "依赖检查", "所有依赖已安装")
        return
    
    dialog = QDialog()
    dialog.setWindowTitle("依赖缺失")
    layout = QVBoxLayout(dialog)
    
    info_label = QLabel(f"以下依赖缺失：{', '.join(missing_deps)}\n选择操作：")
    layout.addWidget(info_label)
    
    radio_check = QRadioButton("1. 检查依赖是否安装（手动确认）")
    radio_install = QRadioButton("2. 自动安装依赖")
    radio_install.setChecked(True)  # 默认选自动安装
    layout.addWidget(radio_check)
    layout.addWidget(radio_install)
    
    confirm_btn = QPushButton("确认")
    confirm_btn.clicked.connect(lambda: handle_choice(dialog, radio_install.isChecked(), missing_deps))
    layout.addWidget(confirm_btn)
    
    dialog.exec_()

def handle_choice(dialog, install, deps):
    if install:
        success = install_dependencies(deps)
        if success:
            QMessageBox.information(None, "安装成功", "依赖安装完成")
        else:
            QMessageBox.critical(None, "安装失败", "依赖安装出错，请手动检查")
    else:
        # 这里可打开终端或显示指引让用户手动检查，简单示例就提示
        QMessageBox.information(None, "手动检查", "请手动确认依赖是否安装，可通过 pip list 等命令查看")
    dialog.accept()

if __name__ == "__main__":
    show_dependency_dialog()

# 程序入口
if __name__ == "__main__":
    try:
        app = QApplication(sys.argv)
        app.setStyleSheet(PCL2StyleLauncher.GLOBAL_STYLE)
        app.setQuitOnLastWindowClosed(False)  # 允许程序在关闭最后一个窗口后继续运行
        
        # 设置中文字体
        font = QFont()
        if platform.system() == "Windows":
            font.setFamily("微软雅黑")
        elif platform.system() == "Darwin":
            font.setFamily("PingFang SC")
        else:
            font.setFamily("SimHei")
        font.setPointSize(10)
        app.setFont(font)
        
        launcher = PCL2StyleLauncher()
        launcher.show()
        launcher.load_servers()
        launcher.refresh_accounts_list()
        launcher.add_log("启动器已启动")
        
        sys.exit(app.exec_())
    except Exception as e:
        error_msg = f"启动器崩溃：\n{str(e)}\n\n建议：1. 检查依赖是否安装 2. 重新安装依赖"
        QMessageBox.critical(None, "致命错误", error_msg)
        print(error_msg)
        sys.exit(1)
