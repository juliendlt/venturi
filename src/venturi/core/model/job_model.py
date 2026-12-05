from pydantic import BaseModel, ConfigDict, Field, RootModel


class JobModel(BaseModel):
    """Un enchaînement de pipelines, lancé par `venturi --job <nom>` ou le planificateur."""

    model_config = ConfigDict(extra="forbid")

    description: str
    # Délai entre deux lancements par le planificateur ; None : lancement manuel seul.
    every_minutes: int | None = Field(default=None, gt=0)
    # Dans l'ordre d'exécution : un échec arrête le job, les suivants sont « non lancés ».
    pipelines: list[str] = Field(min_length=1)


class JobsModel(RootModel[dict[str, JobModel]]):
    def __getitem__(self, name: str) -> JobModel:
        return self.root[name]

    def items(self):
        return self.root.items()
