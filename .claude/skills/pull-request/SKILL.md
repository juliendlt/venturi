---
name: pull-request
description: Livrer une évolution VENTURI selon l'ADR 0006 - branche feat/<sujet>, commit en français, pull request GitHub vers master, fusion par commit de fusion, suppression de la branche distante. À utiliser pour committer, pousser ou fusionner.
---

# Livrer une évolution

Jamais de commit direct sur `master`.

```bash
git checkout master && git pull
git checkout -b feat/<sujet>
# ... travail ...
uv run pytest                       # doit passer
git add <fichiers>                  # jamais data/ produit, ni secrets
git commit -m "<Verbe à l'infinitif> <quoi>"   # message en français
git push -u origin feat/<sujet>
gh pr create --base master --title "<titre>" --body "<description>"
gh pr merge <numéro> --merge
git push origin --delete feat/<sujet>   # si gh ne l'a pas déjà supprimée
git checkout master && git pull
```

## Description de la pull request

- **Quoi** : ce qui change, en 3 à 6 puces.
- **Pourquoi** : la story `US-NN` du backlog.
- **Comment vérifier** : les commandes à lancer, dans l'ordre.
- **ADR** : les décisions ajoutées ou modifiées.

Avant la PR, faire relire par l'agent `architecte` ; après la fusion, demander la
recette au PO (agent `po`) et passer la story à `Livrée` dans `docs/backlog.md`.
