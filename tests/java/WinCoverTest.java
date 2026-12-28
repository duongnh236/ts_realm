package com.fen.tsrealm;

/** Chạy bằng tests/test_win_cover.py. */
public final class WinCoverTest {
    private static int fails;

    private static void check(boolean ok, String what) {
        if (!ok) { fails++; System.out.println("FAIL " + what); }
    }

    public static void main(String[] a) {
        int[] full = {1, 0, 0, 2400, 1080};
        // game phủ kín, không app nào khác: hiện, không chặn
        check(WinCover.shown(new int[][]{full}, 0), "game phủ kín");
        check(!WinCover.blocked(new int[][]{full}, 0, 1200, 500), "không có gì đè");
        // máy ảo cloud: game là cửa sổ, mở app khác thành cửa sổ nhỏ nằm trên một góc
        int[][] w = {{2, 1300, 100, 2300, 900}, {1, 0, 0, 2400, 1080}};
        check(WinCover.shown(w, 1), "game còn hiện cạnh cửa sổ app khác");
        check(WinCover.blocked(w, 1, 1500, 500), "chỗ bị cửa sổ khác đè thì không chạm");
        check(!WinCover.blocked(w, 1, 500, 500), "chỗ game còn hở thì chạm được");
        check(!WinCover.blocked(w, 1, 2300, 500), "mép phải cửa sổ khác không tính");
        // app khác phủ kín game
        int[][] cover = {{1, 200, 100, 1200, 700}, {3, 0, 0, 2400, 1080}};
        check(!WinCover.shown(cover, 0), "bị phủ kín thì coi như không hiện");
        // cửa sổ nằm dưới game không chặn
        int[][] under = {{5, 200, 100, 1200, 700}, {3, 0, 0, 2400, 1080}};
        check(!WinCover.blocked(under, 0, 1500, 500), "cửa sổ dưới game không chặn");
        check(WinCover.shown(under, 0), "game nằm trên");
        // không thấy game: không chặn, không hiện
        check(!WinCover.blocked(w, -1, 1500, 500), "không thấy game thì không chặn");
        check(!WinCover.shown(w, -1), "không thấy game");
        check(!WinCover.shown(new int[][]{{1, 0, 0, 0, 0}}, 0), "khung rỗng");
        if (fails > 0) System.exit(1);
        System.out.println("OK");
    }
}
