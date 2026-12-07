"""flet 0.25 在 Python 3.8 下的兼容补丁（flet 1.x 下自动跳过）

flet/core/tabs.py 中 Tab.before_update 使用了
`isinstance(self.__icon, IconValue)`，而 IconValue 是下标泛型，
Python 3.8 不允许用下标泛型做 isinstance 检查（3.10+ 支持），导致
使用 Tabs 的页面（合同管理、组织与人员）在真实页面上构建时报
"Subscripted generics cannot be used with class and instance checks"。

本补丁在应用启动时替换 Tab.before_update，跳过 icon 枚举检查
（本应用未使用 Tab.icon，安全）。
"""


def patch():
    try:
        import flet
        ver_str = getattr(flet.version, "version", None)
        if not ver_str or tuple(int(x) for x in ver_str.split(".")[:2]) >= (0, 26):
            return  # flet 0.26+ / 1.x 已修复，无需补丁
        from flet.core.tabs import Tab

        def safe_before_update(self):
            self._set_attr_json("iconMargin", self._Tab__icon_margin)

        Tab.before_update = safe_before_update
    except Exception:
        # flet 版本升级后结构变化则跳过
        pass
