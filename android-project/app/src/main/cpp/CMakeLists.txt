cmake_minimum_required(VERSION 3.18.1)
project(read_glue)

add_library(read_glue SHARED read_glue.c)
target_link_libraries(read_glue dl)
