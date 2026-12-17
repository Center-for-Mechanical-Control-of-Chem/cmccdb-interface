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
import EntityTable from '@/components/EntityTable'
import LoadingSpinner from '@/components/LoadingSpinner'
import ReactionCard from '@/components/ReactionCard'
import CopyButton from '@/components/CopyButton'
import DownloadResults from '@/components/DownloadResults'

export default {
  props: {
    searchResults: Array,
    shareable: {type: Boolean, default: true},
  },
  components: {
    EntityTable,
    LoadingSpinner,
    CopyButton,
    ReactionCard,
    DownloadResults,
  },
  data() {
    return {
      formattedResults: [],
      selectedReactions: [],
      showDownloadResults: false,
    }
  },
  computed: {
    fullUrl() {
      return window.location.href
    }
  },
  methods: {
    updateSelectedReactions(event) {
      if (event.target.checked) {
        this.selectedReactions.push(event.target.value)
      } else {
        let idx = this.selectedReactions.indexOf(event.target.value)
        if (idx !== -1) {
          this.selectedReactions.splice(idx, 1)
        }
      }
    },
    goToViewSelected() {
      // store storedSet in vuex so we can retrieve it if user comes back from selected-set
      this.$store.commit('setStoredSet', { query: window.location.search, reactions: this.selectedReactions})
      this.$router.push({ name: 'selected-set', query: {reaction_ids: this.selectedReactions, database: this.$route.query.database}})
    }
  },
  async mounted() {
    this.formattedResults = this.searchResults
    // if query matches storedSet, set selectedReactions
    if (window.location.search == this.$store.state.storedSet?.query) {
      this.selectedReactions = this.$store.state.storedSet.reactions
    }
  },
}
</script>

<template lang="pug">
.search-results-main
  EntityTable(
    :tableData='formattedResults'
    title="Search Results",
    v-slot='{ entities }'
    v-if='formattedResults.length'
    :displaySearch='false'
  ) 
    .action-button-holder
      CopyButton(
        v-if='shareable'
        :textToCopy='fullUrl'
        icon='share'
        buttonText='Shareable Link'
      )
      button(
        :disabled='!formattedResults.length'
        @click='showDownloadResults=true'
      ) Download All Search Results
    ReactionCard(
      v-for='row in entities'
      :reaction='row'
      :isSelectable='true'
      :isSelected='selectedReactions.includes(row.reaction_id)'
      @clickedSelect='updateSelectedReactions'
    )
  transition(
    name='fade'
  )
    .view-selected-container(v-if='selectedReactions.length')
      .view-selected-button(@click='goToViewSelected') View {{selectedReactions.length}} selected reactions
  DownloadResults(
    :reactionIds='formattedResults.map(result => result.reaction_id)'
    :showDownloadResults='showDownloadResults'
    @hideDownloadResults='showDownloadResults=false'
  )
</template>

<style lang="sass" scoped>
@import '@/styles/vars.sass'
@import '@/styles/transition.sass'
.search-results-main
  .action-button-holder
    margin: 0 0 1rem
    display: flex
    flex-wrap: wrap
    align-items: center
    gap: .5rem
  :deep(.table-container .content .pagination)
    display: flex
    flex-wrap: wrap
    gap: .6rem 1rem
    margin: 0
    padding-inline: 0
    .select
      margin-right: auto
  @media (max-width: 72rem)
    :deep(.table-container .content .pagination)
      gap: .5rem
      justify-content: space-between
      .select
        flex-basis: 100%
  @media (max-width: 36rem)
    :deep(.reaction-container .row .info)
      grid-template-columns: minmax(0, 1fr)
      .col.full
        grid-column: 1
    :deep(.table-container .content .pagination)
      font-size: .9rem
      gap: .25rem
      .paginav
        column-gap: .15rem
  @media (max-width: 26rem)
    :deep(.table-container .content .pagination)
      .first, .last
        display: none
  .reaction-container
    text-decoration: none
    .row
      background-color: white
      border-radius: 0.25rem
      padding: 0.75rem
      margin-bottom: 1rem
      transition: 0.25s
      border: 4px solid white
      &:hover
        box-shadow: 0 0 5px $darkgrey
      .select
        input, label
          cursor: pointer
      .reaction-table
        color: black
        overflow-x: wrap
      .info
        display: grid
        grid-template-columns: repeat(2, 50%)
        row-gap: 0.5rem
        column-gap: 1rem
        margin-top: 1rem
        .col.full
          grid-column: 1/3
          button
            font-size: 1.2rem
        .col
          *
            margin-top: 0.5rem
        .smile
          display: flex
          column-gap: 0.5rem
          align-items: center
          margin-top: 0.25rem
          .value
            width: 100%
            white-space: nowrap
            overflow: hidden
            text-overflow: ellipsis
      &.selected
        border-color: $bg-primary
  .view-selected-container
    position: fixed
    bottom: 2rem
    right: 6.5rem
    .view-selected-button
      padding: 0.5rem 1rem
      color: white
      background-color: $bg-primary
      border-radius: 0.25rem
      cursor: pointer
      box-shadow: 0 0 5px $darkgrey
      animation: bounce 5s infinite ease-in-out
      @keyframes bounce
        0%, 20%
          transform: translateY(0)
        10%
          transform: translateY(-10px)

</style>
