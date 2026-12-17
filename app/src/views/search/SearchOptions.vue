<!--
 Copyright 2023 Open Reaction Database Project Authors

 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 See the License for the specific language governing permissions and
 limitations under the License.
-->

<script>
import MultiRangeSlider from "multi-range-slider-vue"

const treatments = {
  BALL_MILL: "Ball Milling",
  TIP_ARRAY: "Tip Array",
  HAND_GRIND: "Hand Grinding",
  TWIN_SCREW: "Twin Screw",
  ANVIL_CELL: "Anvil cell",
  RESONANT_ACOUSTIC_MIXING: "Resonant acoustic mixing",
  CUSTOM: "Other recorded treatment"
}
const ranges = [
  {key: "frequency", label: "Frequency"},
  {key: "duration", label: "Treatment Duration (min)"},
  {key: "g_force", label: "Acceleration (g)"}
]
const materials = [
  {key: "ball_material", label: "Ball Material"},
  {key: "jar_material", label: "Jar Material"},
  {key: "model_name", label: "Equipment Model"}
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

export const filterKeys = new Set([...fields, "component"])
export default {
  components: {MultiRangeSlider},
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
          if (Object.hasOwn(this.components, target)) {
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
    sliderBounds(key) {
      const min = this.values["min_" + key]
      const max = this.values["max_" + key]
      return {minValue: Math.round(Number(min)), maxValue: max === "" ? 100 : Math.round(Number(max))}
    },
    setRange(key, {minValue, maxValue}) {
      // The slider echoes prop changes. Preserve exact values typed in the numeric fields.
      const current = this.sliderBounds(key)
      if (current.minValue === minValue && current.maxValue === maxValue) return
      if (current.minValue !== minValue) this.values["min_" + key] = minValue === 0 ? "" : minValue
      if (current.maxValue !== maxValue) this.values["max_" + key] = maxValue === 100 ? "" : maxValue
    },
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
      if (!Object.keys(params).length) {
        this.error = "Choose at least one filter to search."
        return
      }
      this.$emit("searchOptions", {...params, limit: this.limit || "100"})
    }
  }
}
</script>

<template lang="pug">
form.search-options(@submit.prevent="submit")
  details(:open="sections.components")
    summary.options-title Components
    #searchByReagent.options-container
      .tabs
        button.tab.capitalize(type="button" v-for="mode in ['exact', 'similar', 'substructure']" :key="mode" :class="{selected: matchMode === mode}" :aria-pressed="matchMode === mode" @click="matchMode = mode") {{ mode }}
      .section
        .subtitle General Options
        label.checkbox
          input(type="checkbox" v-model="useStereochemistry")
          | Use Stereochemistry
        label(v-if="matchMode === 'similar'")
          span Similarity Threshold {{ Number(similarity).toFixed(2) }}
          input(type="range" min="0.1" max="1" step="0.01" v-model="similarity")
      .section(v-for="(label, target) in {input: 'Reactants & Reagents', output: 'Products'}" :key="target")
        .subtitle {{ label }}
        .component-row(v-for="(pattern, index) in components[target]" :key="index")
          input(type="text" v-model="components[target][index]" :aria-label="label + ' SMILES ' + (index + 1)" autocomplete="off")
          button(type="button" @click="components[target].splice(index, 1)" :aria-label="'Remove ' + label + ' ' + (index + 1)") Remove
        button(type="button" @click="components[target].push('')" :aria-label="'Add component to ' + label") + Add Component
  details(:open="sections.reactions")
    summary.options-title Reactions
    #searchByReaction.options-container
      label(v-for="field in reactionFields" :key="field.key")
        span.subtitle {{ field.label }}
        input(type="text" v-model="values[field.key]")
      .section(v-for="range in percentages" :key="range.key" role="group" :aria-label="range.label")
        .subtitle {{ range.label }}
        .bounds
          label
            span Minimum
            input(type="number" min="0" max="100" step="any" placeholder="0" v-model="values['min_' + range.key]")
          label
            span Maximum
            input(type="number" min="0" max="100" step="any" placeholder="100" v-model="values['max_' + range.key]")
        MultiRangeSlider(
          v-if="sliderBounds(range.key).minValue < sliderBounds(range.key).maxValue"
          :min="0" :max="100" :step="1" :ruler="false" :label="false" :preventWheel="true"
          v-bind="sliderBounds(range.key)"
          @input="setRange(range.key, $event)"
        )
  details(:open="sections.mechanochemistry")
    summary.options-title Mechanochemistry
    #searchByMechano.options-container
      label
        span.subtitle Treatment Type
        select#treatment(v-model="values.treatment_type")
          option(value="") Any treatment
          option(v-if="values.treatment_type && !treatments[values.treatment_type]" :value="values.treatment_type") {{ values.treatment_type }}
          option(v-for="(label, value) in treatments" :key="value" :value="value") {{ label }}
      .section(v-for="range in ranges" :key="range.key" role="group" :aria-label="range.label")
        .subtitle {{ range.label }}
        .bounds(:class="{'with-units': range.key === 'frequency'}")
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
        span.subtitle {{ field.label }}
        input(type="text" maxlength="200" v-model="values[field.key]")
      label
        span.subtitle Number of Balls
        input(type="number" min="0" max="2147483647" step="1" v-model="values.number_of_balls")
      label
        span.subtitle Liquid-assisted Grinding
        select(v-model="values.liquid_assisted")
          option(value="") Any
          option(value="true") Yes
          option(value="false") No
  details(:open="sections.datasets")
    summary.options-title Datasets
    #searchByDataset.options-container
      label(v-for="field in datasetFields" :key="field.key")
        span.subtitle {{ field.label }}
        input(type="text" v-model="values[field.key]")
  #searchParameters.options-title Search Parameters
  .options-container
    .submit-row
      label
        span Result Limit
        input(type="number" min="1" max="1000" step="1" v-model="limit")
      button.search-button(type="submit") Search
    p.error(v-if="error" role="alert") {{ error }}
</template>

<style lang="sass" scoped>
@import '@/styles/vars'
@import '@/styles/tabs'
.search-options
  min-width: 0
  details
    margin-bottom: 1rem
  .options-title
    font-size: 1.5rem
    line-height: 1.5
    font-weight: 700
    padding: .5rem 1rem
    border-radius: .25rem .25rem 0 0
    background: $bg-primary
    color: white
    overflow-wrap: anywhere
  summary
    display: flex
    justify-content: space-between
    align-items: center
    gap: .75rem
    cursor: pointer
    list-style: none
    &::-webkit-details-marker
      display: none
    &::after
      content: ""
      flex: 0 0 .65rem
      height: .65rem
      box-sizing: border-box
      margin-right: .25rem
      border-right: 3px solid
      border-bottom: 3px solid
      transform: translateY(-20%) rotate(45deg)
  details:not([open]) summary
    border-radius: .25rem
  details[open] summary::after
    transform: translateY(20%) rotate(225deg)
  .options-container
    padding: 1rem
    background: white
    border: 1px solid $medgrey
    border-radius: 0 0 .25rem .25rem
    display: grid
    grid-template-columns: minmax(0, 1fr)
    gap: 1rem
  .subtitle
    display: block
    font-size: 1.25rem
    line-height: 1.35
    font-weight: 700
    margin-bottom: .4rem
  label
    min-width: 0
    display: block
    margin: 0
  .checkbox
    display: flex
    align-items: center
    gap: .45rem
  .tab:not(.selected)
    background: white
    color: $bg-primary
  input:not([type=checkbox]):not([type=range]), select
    display: block
    width: 100%
    min-width: 0
    box-sizing: border-box
    font: inherit
    min-height: 2.25rem
    padding: .3rem .4rem
    border: 1px solid #878787
    border-radius: .2rem
    background: white
    color: inherit
  input[type=range]
    width: 100%
  .bounds
    display: grid
    grid-template-columns: repeat(2, minmax(0, 1fr))
    gap: .625rem
    align-items: end
    &.with-units
      grid-template-columns: repeat(2, minmax(0, 1fr)) 5.5rem
    span
      display: block
      font-size: .9rem
      margin-bottom: .2rem
  .component-row, .submit-row
    display: grid
    align-items: end
    grid-template-columns: minmax(0, 1fr) max-content
    gap: .5rem
  .component-row
    margin-bottom: .5rem
  .search-button
    font-weight: 700
    font-size: 1.2rem
    padding: .4rem 1.25rem
  .error
    color: $bg-secondary
    margin: 0
  @media (max-width: 24rem)
    .options-title
      font-size: 1.2rem
      padding: .6rem
    .options-container
      padding: .75rem
    .bounds.with-units
      grid-template-columns: repeat(2, minmax(0, 1fr))
</style>
