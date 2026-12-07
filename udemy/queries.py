"""The GraphQL documents /udemy/* sends to www.udemy.com/api/2024-01/graphql/.

The server has introspection off, so the fields were found by asking for
them (2026-12-05): a selection returns nothing it was not asked for, and a
field a signed-out visitor may not read fails the WHOLE record ("Scope
'course:read' is required"). Left out for that reason: a quiz's question
count, a practice test's pass mark and whether it is shuffled, and
`subscriptionInfo.inSubscriptions`. Left out on purpose: the visitor's own
state (isEnrolled, userEnrollment, nextCurriculumItem), the app deeplink,
tracking ids, the signed thumbnail link of every lecture (about 600
characters each, hundreds per course), and what only repeats another
field: the same picture in six more sizes, the duration as text
("61h 53m 57s") and the student count rounded down.
"""

_NAMED = "id name url"

_IMAGES = "px240x135 px750x422"

_COUNTS = """
lecturesCount quizzesCount practiceTestsCount practiceTestQuestionsCount codingExercisesCount
practiceAssignmentsCount downloadableResourcesCount rolePlaysCount
"""

# What a search / list row and a full record share.
_CARD = """
id title headline
urlCourseLanding
isFree isPracticeTestCourse hasCertificate enrollable
locale level durationInSeconds publishedOn updatedOn
learningOutcomes prerequisites targetAudience
images { %(images)s }
rating { average count }
enrollments { count }
badges { __typename name }
captions { locale automaticallyGenerated type }
categories { %(named)s subcategories { %(named)s } }
primaryTopic { %(named)s }
""" % {"images": _IMAGES, "named": _NAMED}

_SEARCH_COURSE = _CARD + """
instructors { id name url images { px50x50 } }
curriculum { contentCounts { %s } }
""" % _COUNTS

_COURSE = _CARD + """
description
isPublished private
durationVideoContent
urlCourseTaking urlAutoEnroll
instructors { id name url images { px50x50 } averageRating courseCount learnerCount courseTopics { %(named)s } }
owner { id name url }
topics { %(named)s }
accreditations { type subject level creditCount compliantSince }
promoVideo { url expiresOn }
curriculum {
  contentCounts { %(counts)s }
  sections {
    id title description
    items {
      __typename id title
      ... on Lecture { isPreviewable urlLanding }
      ... on VideoLecture { durationInSeconds }
      ... on ArticleLecture { durationInSeconds }
      ... on AudioLecture { durationInSeconds }
      ... on EBookLecture { durationInSeconds }
      ... on PresentationLecture { durationInSeconds }
      ... on VideoMashupLecture { durationInSeconds }
      ... on Quiz { urlLanding }
      ... on CodingExercise { urlLanding }
      ... on PracticeTest { questionsCount urlLanding }
      ... on PracticeAssignment { urlLanding }
    }
  }
}
""" % {"named": _NAMED, "counts": _COUNTS}

COURSE = "query CourseDetails($id: ID!) { course(id: $id) { %s } }" % _COURSE

COURSE_BY_LINK = ("query CourseDetailsByUrl($landingURL: URL!) { courseByLandingURL(landingURL: $landingURL) { %s } }"
                  % _COURSE)

COURSES = "query CoursesDetails($ids: [ID!]!) { courses(ids: $ids) { %s } }" % _COURSE

COURSES_BY_LINK = ("query CoursesDetailsByUrl($landingURLs: [URL!]!) { coursesByLandingURLs(landingURLs: $landingURLs) { %s } }"
                   % _COURSE)

# The rows of an instructor's course list: the instructor call gives ids,
# this turns them into the same rows a search answers.
COURSE_CARDS = "query CourseCards($ids: [ID!]!) { courses(ids: $ids) { %s } }" % _SEARCH_COURSE

_NAME = "id title urlCourseLanding"

COURSE_NAMES = "query CourseNames($ids: [ID!]!) { courses(ids: $ids) { %s } }" % _NAME

COURSE_NAMES_BY_LINK = ("query CourseNamesByUrl($landingURLs: [URL!]!) { coursesByLandingURLs(landingURLs: $landingURLs) { %s } }"
                        % _NAME)

# The search page's own call, with the fields of _SEARCH_COURSE. The same
# call lists a category, a subcategory or a topic: the context names which,
# filters.pageId carries its id.
SEARCH = """
query CourseSearch($queryString: String, $page: NonNegativeInt = 0, $pageSize: MaxResultsPerPage = 20,
    $sortOrder: CourseSearchSortType, $filters: CourseSearchFilters, $context: CourseSearchContext!) {
  courseSearch(query: $queryString, page: $page, pageSize: $pageSize, sortOrder: $sortOrder, filters: $filters,
               context: $context) {
    results { course { %s } }
    count pageCount page
    filterOptions { label key buckets { value label countWithFilterApplied isSelected } }
  }
}
""" % _SEARCH_COURSE

SUGGESTIONS = """
query AutocompleteSuggestions($searchedPhrase: String!, $filters: SearchAutocompleteRequestFilters!,
    $limit: PositiveInt) {
  searchAutocomplete(query: $searchedPhrase, filters: $filters, limit: $limit) {
    item {
      __typename
      ... on SearchAutocompleteLogItem { phrase: title }
      ... on CourseInstructor { id name url images { px50x50 } }
      ... on Course { id title urlCourseLanding instructors { name } images { px50x50 } }
    }
  }
}
"""

NAV_LIST = """
query GetNavList($name: NavListName = MAIN) {
  navList(name: $name) {
    ... on CategoryNavListItem {
      category { %(named)s }
      children { ... on SubcategoryNavListItem { subcategory { %(named)s } } }
    }
  }
}
""" % {"named": _NAMED}

_TOPIC = "id name url stats { learnerCount } groups { id name }"

TOPIC_SEARCH = "query TopicSearch($query: String, $limit: PositiveInt!) { topicSearch(query: $query, limit: $limit) { %s } }" % _TOPIC

TOPIC = "query Topic($id: ID!) { topic(id: $id) { %s } }" % _TOPIC
