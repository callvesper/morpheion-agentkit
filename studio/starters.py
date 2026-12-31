"""Small editable inputs for the regular commands, independent of the full demonstrations."""

STARTERS = {
    "locks": "修改路径。每行依次为 X、Y、Z、全宽、厚度和扭转角。长度用毫米，角度用度。",
    "ornaments": "修改中心、横轴、纵轴或半厚，控制珠饰的放置和体量。长度用毫米。",
    "material": "修改基色或光泽，先在独立材质球上核对。不会改动工程中的材质槽。",
}


def recipe(key):
    if key == "locks":
        return dict(束组=[dict(名称="curl", 层="fringe", 宽向=[1, 0, 0],
                            路径=[[0, 0, 36, 3, 2, 0], [2, -4, 19, 12, 4, 8],
                                  [0, -6, 4, 8, 3, -6], [-5, -5, -8, 0.2, 0.1, -15]])])
    if key == "ornaments":
        return dict(组名="pendant", 零件=[dict(名="bead", 形="珠", 层="mount", 材质="珀",
                                         中心=[0, 0, 0], 横轴=[5, 0, 0], 纵轴=[0, 0, 7], 半厚=4)])
    if key == "material":
        return dict(试片={"brass": dict(样式="金属", 基色="#e3b669", 光泽=0.8)})
    raise ValueError("Unknown starter")


def guide(key):
    return dict(example_argv=["example", key], file_name=key+".json",
                run_argv=[key, key+".json"], export_argv=["export", key+".json", key+".blend", "--verify"],
                edit_hint=STARTERS[key], full_help=["help", key, "--verbose"])


def identify(raw):
    """Only inspect top-level schema markers. Never guess from names or paths."""
    if type(raw) is not dict:
        return None
    matches = [k for k, signatures in (
        ("locks", {"束组"}), ("ornaments", {"零件", "原组", "线形", "球组", "模板"}),
        ("material", {"试片"}), ("loft", {"部件", "截面", "路径", "函数面"}),
    ) if signatures.intersection(raw)]
    if len(matches) > 1:
        raise ValueError("配方同时包含多类对象，请分开输入")
    return matches[0] if matches else None
