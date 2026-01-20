import pandas as pd
import matplotlib.pyplot as plt

def heatmap_from_df(df: pd.DataFrame, title="Light Map", cad_xy_extent=None):
    pivot = df.pivot_table(index="y", columns="x", values="value")
    Xmin, Xmax = pivot.columns.min(), pivot.columns.max()
    Ymin, Ymax = pivot.index.min(), pivot.index.max()

    plt.figure()
    plt.imshow(pivot.values, origin="lower",
               extent=[Xmin, Xmax, Ymin, Ymax], aspect="auto")
    plt.colorbar(label="Sensor")
    plt.xlabel("X (mm)"); plt.ylabel("Y (mm)")
    plt.title(title)

    if cad_xy_extent is not None:
        xmin, xmax, ymin, ymax = cad_xy_extent
        xs = [xmin, xmax, xmax, xmin, xmin]
        ys = [ymin, ymin, ymax, ymax, ymin]
        plt.plot(xs, ys, linewidth=1.2)

    plt.show()

def cad_extent_xy(cad_path: str):
    try:
        import trimesh
        mesh = trimesh.load(cad_path, force="mesh")
        if not hasattr(mesh, "bounds"):
            mesh = mesh.dump().sum()
        (xmin,ymin,zmin),(xmax,ymax,zmax) = mesh.bounds
        return float(xmin), float(xmax), float(ymin), float(ymax)
    except Exception as e:
        print(f"[WARN] CAD extent 읽기 실패: {e}")
        return None
