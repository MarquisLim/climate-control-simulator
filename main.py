"""Запуск учебного симулятора микроклимата."""

import tkinter as tk

from ui import ClimateApp


def main():
    root = tk.Tk()
    ClimateApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
