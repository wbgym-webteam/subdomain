# TdW - Module

This module is for an event called "Praeventions Taf" (Prevention Day) at the Weinberg Secondary School.


## Current Implementation

Things presented by the admin:
- the course list in .csv with the course name, discription (nullable), max people, room, block (Integer), Column Name
- the list of students, with there emails, class

How the System Works:
- All of it runs on subdomains
- There are Columns and each studends ranks inside each Column all courses by there likeness
- The Students submits there wishes
- The system determines the allocation of what studend visits when what course
    - Each Student has to attend one course from each collumn

Output from the system to the Admins:
- A list for each room, showing who is gonna be in this room and in what block
- The individual allocation is downloadable and may be physically printed out


## Postponed features:
- The individual notification of the course allocation via Email