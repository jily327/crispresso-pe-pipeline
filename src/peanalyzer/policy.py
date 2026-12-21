"""User reporting choices, independent of the historical calculation profiles."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, StrictBool, model_validator


class Policy(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    mode: Literal['direct', 'standard', 'strict'] = 'standard'
    chromosome: StrictBool | None = None
    exact: StrictBool | None = None
    depth_warning: StrictBool = True
    background_control: str | None = None
    extension_policy: Literal['preserve','strict'] | None = None
    consistency_policy: Literal['preserve','strict'] | None = None
    ambiguity_policy: Literal['preserve','strict'] | None = None
    auto_orientation: StrictBool = True

    @model_validator(mode='after')
    def strict(self):
        if self.mode == 'strict' and 'preserve' in (self.extension_policy,self.consistency_policy,self.ambiguity_policy):
            raise ValueError('Strict requires all three withholding policies')
        if self.mode == 'strict' and False in (self.chromosome, self.exact, self.auto_orientation, self.depth_warning):
            raise ValueError('Strict retains all legacy checks and calculations')
        return self

    @classmethod
    def replay(cls, options):
        data = {k:v for k,v in options['jade'].items() if k in cls.model_fields}
        if options['analysis_modes']==['indel_nuclease']:
            data.update(exact=None,chromosome=options.get('analysis_profile')!='standard')
        return cls.model_validate(data).model_dump()

    def resolve(self, targets):
        pe = targets[0].analysis_mode == 'precise_edit'
        if pe and not self.auto_orientation:
            from peanalyzer.pe_reference import native_reference
            if any(native_reference(t).orientation == 'reverse' for t in targets):
                raise ValueError('A reverse-strand reference requires automatic orientation')
        enabled = self.mode != 'direct'
        copies = enabled if self.chromosome is None else self.chromosome
        exact = enabled if self.exact is None else self.exact
        if not pe and len(targets)>1 and not copies:
            raise ValueError('Multi-copy nuclease analysis requires chromosome reconciliation')
        settings = self.model_dump()
        for key in ('extension_policy','consistency_policy','ambiguity_policy'):
            settings[key] = settings[key] or ('strict' if self.mode == 'strict' else 'preserve')
        settings.update(scope_version=2, chromosome=copies if pe or len(targets)>1 else False, exact=pe and exact,
                        mandatory=['paired_identity','fastq_integrity','sample_identity','backend_integrity','reconciliation'],
                        cross_reference='legacy' if settings['consistency_policy']=='strict' else 'individual_only_on_disagreement',
                        correction='raw_minus_control' if self.background_control else None,
                        correction_scope=('Same target, definition, population and effective window. '
                            'Descriptive subtraction only. No clipping or statistical adjustment.'
                            if self.background_control else None))
        return ('advanced' if copies or (pe and exact) else 'standard'), settings
