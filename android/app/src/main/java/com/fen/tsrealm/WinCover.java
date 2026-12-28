package com.fen.tsrealm;

/**
 * Game chạy dạng cửa sổ (máy ảo cloud, chia đôi màn hình) mà người dùng mở app khác: cửa sổ nào đang đè lên game. Thuần Java để
 * test được (tests/java/WinCoverTest.java). Mỗi cửa sổ app = {lớp, trái, trên, phải, dưới} px; lớp càng lớn càng nằm trên.
 */
final class WinCover {
    private WinCover() {}

    /** Game (cửa sổ thứ ``game``) còn hiện: khung không rỗng và không bị một cửa sổ nằm trên phủ kín. */
    static boolean shown(int[][] w, int game) {
        if (game < 0 || game >= w.length) return false;
        int[] g = w[game];
        if (g[3] <= g[1] || g[4] <= g[2]) return false;
        for (int i = 0; i < w.length; i++) {
            int[] o = w[i];
            if (i == game || o[0] <= g[0]) continue;
            if (o[1] <= g[1] && o[2] <= g[2] && o[3] >= g[3] && o[4] >= g[4]) return false;
        }
        return true;
    }

    /** Điểm (x, y) bị cửa sổ nằm trên game đè (chạm vào đó là chạm nhầm sang app kia). Không biết game ở đâu thì không chặn. */
    static boolean blocked(int[][] w, int game, int x, int y) {
        if (game < 0 || game >= w.length) return false;
        int[] g = w[game];
        for (int i = 0; i < w.length; i++) {
            int[] o = w[i];
            if (i == game || o[0] <= g[0]) continue;
            if (x >= o[1] && x < o[3] && y >= o[2] && y < o[4]) return true;
        }
        return false;
    }
}
