# Copies of local submodule edits

These recovery copies were made before aligning source pins to the stable versions selected in ADR-0001. The source checkouts and their local edits were left untouched when these copies were created.

| Source | Original HEAD | Recovery copy |
| --- | --- | --- |
| `linux` | `d06ce6f1eb5eeffd4ebcfde345dc34a98131d106` | [`linux/worktree.patch`](linux/worktree.patch), SHA-256 `f4ca7a564da4a3fe00cb1808bcd11c27c2ea2131dd5edf608fa108938e93fb7f` |
| `applications/kate` | `a6f08be146d98081e8e49330f9b0dc7b7ffd7dbb` | [`kate/worktree.patch`](kate/worktree.patch), SHA-256 `07fbb277dbdea34d7503c94c6cce8057d8be39b76f3832dcf739cf5854972354` |

Kate also had three untracked files. They are copied under [`kate/untracked/`](kate/untracked/) with their original relative paths:

| File | SHA-256 |
| --- | --- |
| `apps/lib/autotests/context_menu_config_test.cpp` | `68685a4bde7f3e259ff95f4681bfeb71466a4f25bb6a447772fb7a8afd98d0fc` |
| `apps/lib/katecontextmenu.cpp` | `5a01b49b815e65a8c757c95c7a5eb3f873f5110acfd1d2e867a61a230c285dc8` |
| `apps/lib/katecontextmenu.h` | `c031627cd70a3eb2f825800c5b5b0497053b736e220c9e4baa3ba717142644d3` |

To restore the tracked Linux edits later, check out the recorded original HEAD in `linux/`, then apply `linux/worktree.patch` with `git -C linux apply --binary architecture/local-worktree-backups/linux/worktree.patch`. The Kate patch can be restored the same way after checking out its recorded HEAD; copy the files from `kate/untracked/` back into `applications/kate/` to restore its untracked additions.

These copies preserve the pre-existing edits. They do not assert that development-branch edits apply to the stable releases selected by the ADR.
