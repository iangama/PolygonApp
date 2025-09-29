import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox

from PyPDF2 import PdfReader
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
import matplotlib.pyplot as plt


# =========================
# Helpers
# =========================

def _to_float(num_str: str):
    """Converte string numérica aceitando vírgula/ponto, espaços e sinal."""
    if num_str is None:
        return None
    s = num_str.strip().replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def extract_coordinates_from_text(text_content: str):
    """
    Extrai coordenadas (E, N) do texto.
    Estratégia:
      1) Regex para textos descritivos (E=... N=...) — aceita E= / E: / E- (idem para N).
      2) Fallback para CSV-like (cabeçalho contendo colunas E e N).
    Retorna: list[(E, N)]
    """
    coords = []

    # ---------- 1) REGEX em texto corrido ----------
    sep = r"[:=\-]"                    # aceita = : ou -
    num = r"([+-]?\d[\d\.,]*)"         # número com ponto/vírgula
    mtr = r"\s*m?"                     # opcional " m"
    between = r"(?:,|;|\)|\(|\s+e\s+|\s+and\s+|,?\s+|\.?\s+)"  # separadores comuns

    rx_en = re.compile(
        rf"[Ee]\s*{sep}\s*{num}{mtr}\s*{between}\s*[Nn]\s*{sep}\s*{num}{mtr}",
        re.IGNORECASE
    )
    rx_ne = re.compile(
        rf"[Nn]\s*{sep}\s*{num}{mtr}\s*{between}\s*[Ee]\s*{sep}\s*{num}{mtr}",
        re.IGNORECASE
    )

    matches = rx_en.findall(text_content)
    if not matches:
        inv = rx_ne.findall(text_content)
        if inv:
            # inverter pares capturados para (E, N)
            matches = [(e, n) for (n, e) in inv]

    for e_str, n_str in matches:
        e_val, n_val = _to_float(e_str), _to_float(n_str)
        if e_val is not None and n_val is not None:
            coords.append((e_val, n_val))

    if coords:
        # Remove duplicação primeiro/último (comum em memoriais)
        if len(coords) > 1 and coords[0] == coords[-1]:
            coords.pop()
        return coords

    # ---------- 2) FALLBACK CSV-like ----------
    lines = text_content.splitlines()
    header_idx = None
    e_col = n_col = -1

    for idx, line in enumerate(lines):
        parts = re.split(r"[;\t, ]+", line.strip())
        up = [p.strip().upper() for p in parts if p.strip()]
        if not up:
            continue
        if ("E" in up) and ("N" in up):
            header_idx = idx
            try:
                e_col = up.index("E")
                n_col = up.index("N")
            except ValueError:
                continue
            break

    if header_idx is None or e_col == -1 or n_col == -1:
        messagebox.showerror(
            "Erro de Processamento",
            "Não encontrei coordenadas por Regex e também não localizei cabeçalho com colunas 'E' e 'N'."
        )
        return []

    for line in lines[header_idx + 1:]:
        line = line.strip()
        if not line:
            continue
        parts = re.split(r"[;\t, ]+", line)
        if len(parts) <= max(e_col, n_col):
            continue
        e_val, n_val = _to_float(parts[e_col]), _to_float(parts[n_col])
        if e_val is not None and n_val is not None:
            coords.append((e_val, n_val))

    if coords and len(coords) > 1 and coords[0] == coords[-1]:
        coords.pop()

    if not coords:
        messagebox.showerror("Erro de Extração", "Nenhuma coordenada válida E/N foi extraída do arquivo.")
    return coords


def _only_polygons(geom: BaseGeometry):
    """
    Garante que vamos trabalhar só com partes poligonais:
    - Se for Polygon, retorna [geom]
    - Se for MultiPolygon, retorna lista de polígonos
    - Se for GeometryCollection, filtra só os polígonos
    """
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return list(geom.geoms)
    if geom.geom_type == "GeometryCollection":
        return [g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon")]
    return []


def create_polygon_data(coordinates):
    """Cria um polígono Shapely e retorna área, perímetro e lista de coordenadas."""
    if len(coordinates) < 3:
        messagebox.showerror("Erro de Geometria", "São necessárias pelo menos 3 coordenadas para formar um polígono.")
        return None

    try:
        polygon = Polygon(coordinates)
        if not polygon.is_valid:
            polygon = polygon.buffer(0)  # tenta corrigir autointerseções
        if polygon.is_empty:
            messagebox.showerror("Erro de Geometria", "Não foi possível construir um polígono válido com os pontos.")
            return None

        # Se virou multipolígono/coleção, unir apenas partes poligonais
        polys = _only_polygons(polygon)
        if not polys:
            messagebox.showerror("Erro de Geometria", "A geometria resultante não contém partes poligonais.")
            return None

        union = unary_union(polys) if len(polys) > 1 else polys[0]

        return {
            "polygon": union,
            "area": float(union.area),
            "perimeter": float(union.length),
            "coordinates_list": list(union.exterior.coords) if union.geom_type == "Polygon" else None
        }
    except Exception as e:
        messagebox.showerror("Erro de Polígono", f"Ocorreu um erro ao criar o polígono: {e}")
        return None


def plot_polygon(geom: BaseGeometry):
    """Plota Polygon/MultiPolygon com matplotlib, sem usar descartes/PolygonPatch."""
    if not geom:
        return
    try:
        # Coleção de polígonos para desenhar
        geoms = _only_polygons(geom)
        if not geoms:
            messagebox.showerror("Erro de Plotagem", "Não há partes poligonais para desenhar.")
            return

        fig, ax = plt.subplots(figsize=(8, 8))

        # Desenha cada polígono
        for g in geoms:
            x, y = g.exterior.xy
            ax.fill(x, y, alpha=0.5)
            ax.plot(x, y)

            # buracos (interiors)
            for ring in g.interiors:
                xi, yi = ring.xy
                ax.fill(xi, yi, alpha=1.0, facecolor="white")
                ax.plot(xi, yi)

        # bounds globais
        min_x, min_y, max_x, max_y = geom.bounds
        dx, dy = (max_x - min_x), (max_y - min_y)
        if dx == 0: dx = 1.0
        if dy == 0: dy = 1.0
        ax.set_xlim(min_x - dx * 0.1, max_x + dx * 0.1)
        ax.set_ylim(min_y - dy * 0.1, max_y + dy * 0.1)
        ax.set_aspect('equal', adjustable='box')

        plt.title("Visualização do Polígono do Terreno")
        plt.xlabel("Coordenada E (Leste)")
        plt.ylabel("Coordenada N (Norte)")
        plt.grid(True, alpha=0.4)
        plt.tight_layout()
        plt.show()
    except Exception as e:
        messagebox.showerror("Erro de Plotagem", f"Não foi possível plotar o polígono: {e}")


# =========================
# Interface (Tkinter)
# =========================

class PolygonApp:
    def __init__(self, master):
        self.master = master
        master.title("Gerador de Polígono de Terreno")
        master.geometry("520x360")
        master.resizable(False, False)

        self.filepath = tk.StringVar()
        self.area_var = tk.StringVar(value="Área: -")
        self.perimeter_var = tk.StringVar(value="Perímetro: -")

        # Frame principal
        self.main_frame = tk.Frame(master, padx=15, pady=15, bg="#f0f0f0")
        self.main_frame.pack(fill=tk.BOTH, expand=True)

        # Título
        tk.Label(
            self.main_frame, text="Gerador de Polígono",
            font=("Arial", 16, "bold"), bg="#f0f0f0"
        ).pack(pady=10)

        # Seleção de arquivo
        file_frame = tk.Frame(self.main_frame, bg="#f0f0f0")
        file_frame.pack(pady=5, fill=tk.X)

        tk.Label(file_frame, text="Arquivo Selecionado:", bg="#f0f0f0", font=("Arial", 10)).pack(side=tk.LEFT, padx=5)
        tk.Entry(file_frame, textvariable=self.filepath, width=40, state="readonly", font=("Arial", 10))\
            .pack(side=tk.LEFT, expand=True, fill=tk.X, padx=5)
        tk.Button(
            file_frame, text="Buscar", command=self.browse_file,
            font=("Arial", 10), bg="#007bff", fg="white",
            activebackground="#0056b3", activeforeground="white"
        ).pack(side=tk.RIGHT, padx=5)

        # Botão processar
        tk.Button(
            self.main_frame, text="Processar Arquivo e Gerar Polígono",
            command=self.process_selected_file, font=("Arial", 12, "bold"),
            bg="#28a745", fg="white", activebackground="#218838", activeforeground="white"
        ).pack(pady=18)

        # Resultados
        results = tk.LabelFrame(self.main_frame, text="Resultados do Polígono",
                                padx=10, pady=10, bg="#ffffff", font=("Arial", 10, "bold"))
        results.pack(pady=10, fill=tk.X)

        tk.Label(results, textvariable=self.area_var, bg="#ffffff", font=("Arial", 11)).pack(anchor=tk.W, pady=2)
        tk.Label(results, textvariable=self.perimeter_var, bg="#ffffff", font=("Arial", 11)).pack(anchor=tk.W, pady=2)

        # Centralizar janela
        master.update_idletasks()
        sw, sh = master.winfo_screenwidth(), master.winfo_screenheight()
        ww, wh = master.winfo_width(), master.winfo_height()
        x, y = (sw // 2) - (ww // 2), (sh // 2) - (wh // 2)
        master.geometry(f"{ww}x{wh}+{x}+{y}")

    def browse_file(self):
        """Diálogo para o usuário selecionar CSV/TXT/PDF."""
        fp = filedialog.askopenfilename(
            title="Selecione o arquivo de coordenadas",
            filetypes=[
                ("Arquivos de Dados", "*.csv *.txt *.pdf"),
                ("CSV", "*.csv"), ("Texto", "*.txt"), ("PDF", "*.pdf")
            ]
        )
        if fp:
            self.filepath.set(fp)
            self.area_var.set("Área: -")
            self.perimeter_var.set("Perímetro: -")

    def process_selected_file(self):
        """Lê o arquivo, extrai coordenadas e exibe resultados/plot."""
        current_filepath = self.filepath.get()
        if not current_filepath:
            messagebox.showwarning("Nenhum Arquivo Selecionado", "Por favor, selecione um arquivo primeiro.")
            return

        if not os.path.exists(current_filepath):
            messagebox.showerror("Arquivo Não Encontrado", f"O arquivo '{current_filepath}' não existe.")
            return

        ext = os.path.splitext(current_filepath)[1].lower().strip(".")
        text_content = ""

        if ext in ("csv", "txt"):
            try:
                with open(current_filepath, "r", encoding="utf-8") as f:
                    text_content = f.read()
            except Exception as e:
                messagebox.showerror("Erro de Leitura", f"Não foi possível ler o arquivo '{current_filepath}': {e}")
                return
        elif ext == "pdf":
            try:
                reader = PdfReader(current_filepath)
                for page in reader.pages:
                    page_text = page.extract_text() or ""
                    text_content += page_text + "\n"
                if not text_content.strip():
                    messagebox.showwarning(
                        "Aviso de PDF",
                        "Não foi possível extrair texto do PDF. Se for escaneado (imagem), será necessário OCR (ex.: pytesseract)."
                    )
                    return
            except Exception as e:
                messagebox.showerror("Erro de Leitura PDF", f"Não foi possível extrair texto do PDF: {e}")
                return
        else:
            messagebox.showwarning("Formato Inválido", f"Formato '{ext}' não suportado. Selecione .csv, .txt ou .pdf.")
            return

        if not text_content:
            messagebox.showerror("Erro", "Nenhum conteúdo foi extraído do arquivo.")
            return

        coordinates = extract_coordinates_from_text(text_content)
        if not coordinates:
            return

        poly = create_polygon_data(coordinates)
        if not poly:
            return

        self.area_var.set(f"Área: {poly['area']:.2f} unidades²")
        self.perimeter_var.set(f"Perímetro: {poly['perimeter']:.2f} unidades")
        plot_polygon(poly["polygon"])


# =========================
# Main
# =========================

if __name__ == "__main__":
    root = tk.Tk()
    app = PolygonApp(root)
    root.mainloop()
