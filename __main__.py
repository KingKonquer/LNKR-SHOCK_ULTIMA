import logging
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication


# Fix imports when running directly
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


from lnkr_os.launcher import LaunchManager
from lnkr_os.library import GameLibrary
from lnkr_os.storage import LibraryDatabase, default_data_directory
from lnkr_os.ui import MainWindow


# Get the correct icon path
def resource_path(filename):
    if hasattr(sys, "_MEIPASS"):
        base_path = Path(sys._MEIPASS)
    else:
        base_path = Path(__file__).resolve().parent

    return str(base_path / filename)


def main() -> int:

    # Logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    # Windows taskbar application ID
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "LNKRStudios.LNKRShock.Ultima"
        )

    # Create QApplication
    application = QApplication(sys.argv)

    application.setApplicationName("LNKR-SHOCK ULTIMA")
    application.setOrganizationName("LNKR Studios")

    # Load Logo.ico
    icon_path = resource_path("Logo.ico")

    logging.info("Loading icon from: %s", icon_path)

    app_icon = QIcon(icon_path)

    if app_icon.isNull():
        logging.error("Failed to load Logo.ico from %s", icon_path)
    else:
        logging.info("Logo.ico loaded successfully!")

    # Set application icon
    application.setWindowIcon(app_icon)

    # Setup storage
    data_directory = default_data_directory()
    data_directory.mkdir(parents=True, exist_ok=True)

    # Initialize services
    database = LibraryDatabase()
    library = GameLibrary(database)
    launcher = LaunchManager(database)

    # Create main window
    window = MainWindow(database, library, launcher)

    # Set window icon
    window.setWindowIcon(app_icon)

    # Show application
    window.show()

    # Start application event loop
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())