<script>
const treatments = {
  BALL_MILL: "Ball milling",
  TIP_ARRAY: "Tip array",
  HAND_GRIND: "Hand grinding",
  TWIN_SCREW: "Twin-screw extrusion",
  ANVIL_CELL: "Anvil cell",
  RESONANT_ACOUSTIC_MIXING: "Resonant acoustic mixing",
  CUSTOM: "Other recorded treatment"
}
const ranges = [
  {key: "frequency", label: "Frequency or rotation speed"},
  {key: "duration", label: "Treatment duration (min)"},
  {key: "g_force", label: "Acceleration (g)"}
]
const materials = [
  {key: "ball_material", label: "Ball material"},
  {key: "jar_material", label: "Jar or cell material"},
  {key: "model_name", label: "Equipment model"}
]
const reactionFields = [
  {key: "reaction_ids", label: "Reaction ID"},
  {key: "reaction_smarts", label: "Reaction SMARTS"}
]
const datasetFields = [
  {key: "dataset_ids", label: "Dataset ID"},
  {key: "dois", label: "Publication DOI"}
]
const percentages = [
  {key: "yield", label: "Yield (%)"},
  {key: "conversion", label: "Conversion (%)"}
]
const lookupIds = ["reaction_ids", "dataset_ids", "dois", "treatment_type"]
const fields = [
  ...reactionFields, ...datasetFields, ...materials, "treatment_type", "liquid_assisted", "number_of_balls",
  ...[...ranges, ...percentages].flatMap(({key}) =>
    percentages.some(field => field.key === key) ? ["min_" + key, "max_" + key] : [key + "_min", key + "_max"])
].map(field => typeof field === "string" ? field : field.key)

export default {
  emits: ["searchOptions"],
  data() {
    return {
      treatments, ranges, materials, reactionFields, datasetFields, percentages,
      components: {input: [], output: []},
      matchMode: "exact",
      useStereochemistry: false,
      similarity: 0.5,
      values: {},
      frequencyUnit: "HERTZ",
      limit: "100",
      error: "",
      sections: {},
    }
  },
  watch: {
    "$route.query": {
      immediate: true,
      handler(query) {
        this.values = Object.fromEntries(fields.map(key => [key, String(query[key] ?? "")]))
        this.components = {input: [], output: []}
        this.matchMode = "exact"
        for (const component of [].concat(query.component || [])) {
          const [pattern, target, mode] = String(component).split(";")
          if (target in this.components) {
            this.components[target].push(pattern)
            this.matchMode = mode
          }
        }
        this.useStereochemistry = String(query.use_stereochemistry) === "true"
        this.similarity = Number(query.similarity) || 0.5
        this.frequencyUnit = query.frequency_unit === "RPM" ? "RPM" : "HERTZ"
        this.limit = String(query.limit || "100")
        this.error = ""
        this.sections = {
          mechanochemistry: true,
          components: Boolean(this.components.input.length || this.components.output.length),
          reactions: [...reactionFields.map(field => field.key), "min_yield", "max_yield", "min_conversion", "max_conversion"]
            .some(key => this.values[key] !== ""),
          datasets: datasetFields.some(field => this.values[field.key] !== "")
        }
      }
    }
  },
  methods: {
    submit() {
      this.error = ""
      const params = Object.fromEntries(Object.entries(this.values)
        .map(([key, value]) => [key, String(value).trim()])
        .filter(([, value]) => value !== ""))
      if (lookupIds.some(key => params[key]?.includes(","))) {
        this.error = "Choose one value per field. Use Advanced Search to match alternatives."
        return
      }
      for (const {key, label} of [...this.ranges, ...this.percentages]) {
        const [min, max] = this.percentages.some(field => field.key === key)
          ? [params["min_" + key], params["max_" + key]]
          : [params[key + "_min"], params[key + "_max"]]
        if (min !== undefined && max !== undefined && Number(min) > Number(max)) {
          this.error = `${label} minimum must be at most the maximum.`
          return
        }
      }
      for (const {key} of this.percentages) {
        if (params["min_" + key] !== undefined || params["max_" + key] !== undefined) {
          params["min_" + key] ??= "0"
          params["max_" + key] ??= "100"
        }
      }
      if (params.frequency_min !== undefined || params.frequency_max !== undefined) {
        params.frequency_unit = this.frequencyUnit
      }
      const component = Object.entries(this.components).flatMap(([target, patterns]) =>
        patterns.map(pattern => pattern.trim()).filter(Boolean)
          .map(pattern => `${pattern};${target};${this.matchMode}`))
      if (component.length) {
        params.component = component
        if (this.useStereochemistry) params.use_stereochemistry = "true"
        if (this.matchMode === "similar") params.similarity = this.similarity
      }
      this.$emit("searchOptions", {...params, limit: this.limit || "100"})
    }
  }
}
</script>

<template lang="pug">
form.search-options(@submit.prevent="submit")
  details(:open="sections.mechanochemistry")
    summary Mechanochemistry
    .fields
      label
        span Treatment type
        select(v-model="values.treatment_type")
          option(value="") Any treatment
          option(v-if="values.treatment_type && !treatments[values.treatment_type]" :value="values.treatment_type") {{ values.treatment_type }}
          option(v-for="(label, value) in treatments" :key="value" :value="value") {{ label }}
      label
        span Liquid-assisted grinding
        select(v-model="values.liquid_assisted")
          option(value="") Any
          option(value="true") Yes
          option(value="false") No
      fieldset.range(v-for="range in ranges" :key="range.key" :class="{ 'has-unit': range.key === 'frequency' }")
        legend {{ range.label }}
        label
          span Minimum
          input(type="number" step="any" min="0" v-model="values[range.key + '_min']")
        label
          span Maximum
          input(type="number" step="any" min="0" v-model="values[range.key + '_max']")
        label(v-if="range.key === 'frequency'")
          span Units
          select(v-model="frequencyUnit")
            option(value="HERTZ") Hz
            option(value="RPM") RPM
      label(v-for="field in materials" :key="field.key")
        span {{ field.label }}
        input(type="text" maxlength="200" v-model="values[field.key]")
      label
        span Number of balls
        input(type="number" min="0" max="2147483647" step="1" v-model="values.number_of_balls")
  details(:open="sections.components")
    summary Components
    .fields
      label
        span Match mode
        select(v-model="matchMode")
          option(value="exact") Exact
          option(value="similar") Similar
          option(value="substructure") Substructure
      label.checkbox
        input(type="checkbox" v-model="useStereochemistry")
        span Use stereochemistry
      label(v-if="matchMode === 'similar'")
        span Similarity threshold
        input(type="number" min="0.1" max="1" step="0.01" v-model="similarity")
      fieldset.component-list(v-for="(label, target) in {input: 'Reactants and reagents', output: 'Products'}" :key="target")
        legend {{ label }}
        .component-row(v-for="(pattern, index) in components[target]" :key="index")
          input(type="text" v-model="components[target][index]" :aria-label="label + ' SMILES ' + (index + 1)" autocomplete="off")
          button(type="button" @click="components[target].splice(index, 1)" :aria-label="'Remove ' + label + ' ' + (index + 1)") Remove
        button(type="button" @click="components[target].push('')") {{ target === "input" ? "Add reactant or reagent" : "Add product" }}
  details(:open="sections.reactions")
    summary Reactions
    .fields
      label(v-for="field in reactionFields" :key="field.key")
        span {{ field.label }}
        input(type="text" v-model="values[field.key]")
      fieldset.range(v-for="range in percentages" :key="range.key")
        legend {{ range.label }}
        label
          span Minimum
          input(type="number" min="0" max="100" step="any" v-model="values['min_' + range.key]")
        label
          span Maximum
          input(type="number" min="0" max="100" step="any" v-model="values['max_' + range.key]")
  details(:open="sections.datasets")
    summary Datasets
    .fields
      label(v-for="field in datasetFields" :key="field.key")
        span {{ field.label }}
        input(type="text" v-model="values[field.key]")
  .submit-row
    label
      span Result limit
      input(type="number" min="1" max="1000" step="1" v-model="limit")
    button.search-button(type="submit") Search
  p.error(v-if="error" role="alert") {{ error }}
</template>

<style lang="sass" scoped>
@import '@/styles/vars.sass'
.search-options
  display: grid
  gap: .75rem
  details
    border: 1px solid $medgrey
    border-radius: .35rem
    overflow: hidden
  summary
    cursor: pointer
    padding: .65rem .8rem
    font-weight: 700
    background: #f5f6f7
  .fields
    display: grid
    gap: .75rem
    padding: .8rem
  label
    min-width: 0
    display: grid
    gap: .2rem
  .checkbox
    display: flex
    align-items: center
    gap: .45rem
  input:not([type=checkbox]), select
    box-sizing: border-box
    width: 100%
    min-width: 0
    padding: .4rem
    font: inherit
  fieldset
    min-width: 0
    padding: 0
    margin: 0
    border: 0
  legend
    font-weight: 600
    margin-bottom: .2rem
    padding: 0
  .range, .component-list
    display: grid
    gap: .45rem
  .range
    grid-template-columns: repeat(2, minmax(0, 1fr))
    &.has-unit
      grid-template-columns: repeat(3, minmax(0, 1fr))
  .component-row, .submit-row
    display: grid
    align-items: end
    grid-template-columns: minmax(0, 1fr) max-content
    gap: .5rem
  .search-button
    font-weight: 700
  .error
    color: #8c2525
    margin: 0
</style>
