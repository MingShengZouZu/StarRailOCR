"""全自动游戏导航状态机：启动游戏 -> 过进入界面/弹窗 -> 开背包 -> 切「养成材料」-> 归顶。"""

from __future__ import annotations

import time
from typing import Callable

import numpy as np

from .config import ScanConfig, norm_to_px
from .ocr_engine import OCREngine
from .window import SC_B, SC_ESC, AbortWatcher, GameWindow, discover_game_exe, launch_game


def _crop(img: np.ndarray, rect: tuple[int, int, int, int]) -> np.ndarray:
    x1, y1, x2, y2 = rect
    return img[y1:y2, x1:x2]


class GameNavigator:
    """负责将崩铁从任意状态（未启动 / 启动页 / 大世界 / 背包其他页签）安全带到「养成材料」顶部。"""

    def __init__(
        self,
        config: ScanConfig,
        ocr: OCREngine,
        on_log: Callable[[str], None] = print,
    ) -> None:
        self.config = config
        self.ocr = ocr
        self._log = on_log

    def _read_bag_header(self, gw: GameWindow) -> str:
        assert gw.rect is not None
        hdr_px = norm_to_px(self.config.rois.bag_header_roi, gw.rect.width, gw.rect.height)
        return self.ocr.read_text(gw.capture_region(hdr_px), joiner=" ")

    def _scroll_to_top(self, gw: GameWindow, watcher: AbortWatcher) -> None:
        assert gw.rect is not None
        grid_px = norm_to_px(self.config.rois.grid.grid_region, gw.rect.width, gw.rect.height)
        ax = (grid_px[0] + grid_px[2]) // 2
        ay = (grid_px[1] + grid_px[3]) // 2
        # 向上大幅滚轮归顶（确保从第 1 行第 1 格开始扫描）
        gw.scroll(ax, ay, notches=45, step_delay=0.008, abort_event=watcher.event)
        watcher.sleep(0.25)

    def ensure_game_window(self, gw: GameWindow, watcher: AbortWatcher) -> bool:
        """确保游戏窗口已启动并置于前台；成功返回 True，急停返回 False。"""
        if gw.try_find() is not None:
            gw.find_and_focus()
            return True

        if not self.config.auto_launch:
            raise RuntimeError(
                "未找到《崩坏：星穹铁道》游戏窗口，且已禁用自动启动（--no-launch）。"
            )

        exe = discover_game_exe(self.config.game_exe_path)
        if exe is None:
            raise FileNotFoundError(
                "未检测到正在运行的崩铁窗口，也未能自动定位 StarRail.exe。"
                "请通过 --game-exe 或 config.json 的 game_exe_path 指定 StarRail.exe 路径。"
            )

        self._log(f"[自动启动] 正在启动游戏: {exe}")
        launch_game(exe)

        deadline = time.monotonic() + self.config.launch_timeout
        while time.monotonic() < deadline:
            if watcher.aborted:
                return False
            if gw.try_find() is not None:
                self._log("[自动启动] 已检测到游戏窗口，等待画面初始化...")
                if watcher.sleep(2.0):
                    return False
                gw.find_and_focus()
                return True
            if watcher.sleep(1.0):
                return False

        raise TimeoutError(f"等待游戏窗口出现超时（{self.config.launch_timeout:.0f}s）。")

    def ensure_upgrade_bag_ready(self, gw: GameWindow, watcher: AbortWatcher) -> bool:
        """从任意起点进入背包「养成材料」页签并归顶；成功返回 True，急停返回 False。"""
        if not self.ensure_game_window(gw, watcher):
            return False

        if not self.config.auto_navigate:
            return True

        assert gw.rect is not None
        w, h = gw.rect.width, gw.rect.height
        tab_x = int(round(self.config.rois.upgrade_tab_pos[0] * w))
        tab_y = int(round(self.config.rois.upgrade_tab_pos[1] * h))
        enter_roi = norm_to_px((0.30, 0.72, 0.70, 0.95), w, h)

        deadline = time.monotonic() + self.config.enter_game_timeout
        attempt = 0
        already_in_upgrade = False
        b_sent_logged = False

        while time.monotonic() < deadline:
            if watcher.aborted:
                return False

            hdr = self._read_bag_header(gw)
            if "养成材料" in hdr:
                if attempt == 0:
                    already_in_upgrade = True
                self._log("[自动导航] 已确认处于背包「养成材料」页签。")
                if already_in_upgrade:
                    self._scroll_to_top(gw, watcher)
                else:
                    # 等待背包淡入动画彻底稳定再开扫
                    if watcher.sleep(0.4):
                        return False
                return not watcher.aborted

            if "背包" in hdr:
                self._log("[自动导航] 已在背包界面，正在切换至「养成材料」页签...")
                gw.click(tab_x, tab_y)
                if watcher.sleep(0.6):
                    return False
                attempt += 1
                continue

            # 检查是否处于「点击进入 / 开始游戏」封面界面
            enter_txt = self.ocr.read_text(gw.capture_region(enter_roi), joiner="")
            if any(kw in enter_txt for kw in ("点击进入", "开始游戏", "进入游戏")):
                self._log(
                    f"[自动导航] 检测到进入界面，点击进入游戏并等待加载（{self.config.post_enter_wait:.0f}s）..."
                )
                gw.click(w // 2, h // 2)
                if watcher.sleep(self.config.post_enter_wait):
                    return False
                attempt = 0
                continue

            # 尝试按 B 打开背包，并留足 1.2s 给背包打开动画（不乱发 Esc 避免刚进大世界就打开手机菜单）
            if not b_sent_logged:
                self._log("[自动导航] 等待大世界就绪并按 B 打开背包...")
                b_sent_logged = True
            gw.press_key(SC_B)
            if watcher.sleep(1.2):
                return False

            hdr_after = self._read_bag_header(gw)
            if "背包" in hdr_after or "养成材料" in hdr_after:
                attempt += 1
                continue

            # 若按 B 无效，先点底部空白处关闭月卡/签到弹窗；连续多次仍无效才发一次 Esc 退回大世界
            gw.click(w // 2, int(h * 0.92))
            if attempt >= 3 and attempt % 3 == 0:
                if watcher.sleep(0.3):
                    return False
                gw.press_key(SC_ESC)
                if watcher.sleep(0.8):
                    return False
            else:
                if watcher.sleep(1.0):
                    return False
            attempt += 1

        raise TimeoutError(
            f"在 {self.config.enter_game_timeout:.0f}s 内未能自动进入背包「养成材料」页签，"
            "请确认游戏已进入大世界或手动打开背包后重试。"
        )
